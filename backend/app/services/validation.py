from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from app.schemas import FileValidationSummary, UploadValidationRead, ValidationIssue
from app.services.io import CsvReadError, read_csv_flexible


FILE_TYPES = {
    "sku_operations": {
        "date": "stat_date",
        "sku": "sku_code",
        "required": [
            "stat_date",
            "sku_code",
            "sku_name",
            "units_sold",
            "paid_amount",
        ],
        "numeric": [
            "impressions",
            "clicks",
            "visitors",
            "order_count",
            "units_sold",
            "paid_amount",
            "platform_subsidy_amount",
            "ad_spend",
            "ad_attributed_sales",
            "refund_amount",
            "refund_order_count",
            "current_inventory",
            "sales_limit_price",
        ],
        "duplicate_keys": ["stat_date", "shop_id", "sku_code"],
    },
    "sku_costs": {
        "date": "effective_date",
        "sku": "sku_code",
        "required": [
            "sku_code",
            "cost_mode",
            "effective_date",
        ],
        "numeric": [
            "batch_quantity",
            "unit_purchase_cost",
            "cost_lower_bound",
            "cost_upper_bound",
            "packaging_cost_per_unit",
            "shipping_cost_per_unit",
            "platform_fee_rate",
            "other_variable_cost_per_unit",
            "expected_rebate_per_unit",
            "confirmed_rebate_per_unit",
            "min_allowed_price",
            "recommended_retail_price",
            "lead_time_days",
        ],
        "duplicate_keys": ["sku_code", "effective_date"],
    },
    "refunds_reviews": {
        "date": "event_date",
        "sku": "sku_code",
        "required": ["event_date", "shop_id", "sku_code", "event_type", "anonymous_order_id", "refund_amount"],
        "numeric": ["refund_amount", "rating", "ai_confidence"],
        "duplicate_keys": ["event_date", "shop_id", "sku_code", "anonymous_order_id"],
    },
}


@dataclass
class ValidationPayload:
    upload_id: str
    shop_id: str
    files: dict[str, Path]
    frames: dict[str, pd.DataFrame] = field(default_factory=dict)


class DataValidationService:
    def validate_files(self, payload: ValidationPayload) -> UploadValidationRead:
        summaries: list[FileValidationSummary] = []
        blocking: list[ValidationIssue] = []
        warnings: list[ValidationIssue] = []
        sku_sets: dict[str, set[str]] = {}

        for file_type, path in payload.files.items():
            try:
                frame = read_csv_flexible(path)
            except CsvReadError as exc:
                issue = ValidationIssue(level="error", file_type=file_type, message=exc.message)
                blocking.append(issue)
                summaries.append(
                    FileValidationSummary(
                        file_type=file_type,
                        filename=path.name,
                        row_count=0,
                        sku_count=0,
                        required_fields_ok=False,
                        issues=[issue],
                    )
                )
                continue

            payload.frames[file_type] = frame
            summary = self._validate_frame(file_type, path.name, frame)
            summaries.append(summary)
            for issue in summary.issues:
                if issue.level == "error":
                    blocking.append(issue)
                else:
                    warnings.append(issue)
            sku_field = FILE_TYPES[file_type]["sku"]
            if sku_field in frame.columns:
                sku_sets[file_type] = set(frame[sku_field].dropna().astype(str))

        ops_skus = sku_sets.get("sku_operations", set())
        cost_skus = sku_sets.get("sku_costs", set())
        refund_skus = sku_sets.get("refunds_reviews", set())
        missing_cost = sorted(ops_skus - cost_skus)
        if missing_cost:
            issue = ValidationIssue(
                level="warning",
                file_type="sku_costs",
                field="sku_code",
                message="经营SKU没有成本记录，相关SKU会降级为估算模式或无法计算确定性贡献利润。",
                rows=[],
            )
            warnings.append(issue)
            self._attach_issue(summaries, "sku_costs", issue)

        unknown_refunds = sorted(refund_skus - ops_skus)
        if unknown_refunds:
            issue = ValidationIssue(
                level="warning",
                file_type="refunds_reviews",
                field="sku_code",
                message=f"退款评价中存在经营表无法识别的SKU：{', '.join(unknown_refunds[:8])}",
                rows=[],
            )
            warnings.append(issue)
            self._attach_issue(summaries, "refunds_reviews", issue)

        completeness = self._completeness(payload.frames)
        return UploadValidationRead(
            upload_id=payload.upload_id,
            shop_id=payload.shop_id,
            can_start_analysis=len(blocking) == 0 and completeness["level"] != "blocked",
            completeness_level=completeness["level"],
            available_features=completeness["available"],
            unavailable_features=completeness["unavailable"],
            missing_for_next_level=completeness["missing"],
            files=summaries,
            blocking_errors=blocking,
            warnings=warnings,
        )

    def _completeness(self, frames: dict[str, pd.DataFrame]) -> dict[str, list[str] | str]:
        ops = frames.get("sku_operations", pd.DataFrame())
        costs = frames.get("sku_costs", pd.DataFrame())
        refunds = frames.get("refunds_reviews", pd.DataFrame())
        ops_cols = set(ops.columns)
        cost_cols = set(costs.columns)
        refund_cols = set(refunds.columns)
        has_cost_estimate = "unit_purchase_cost" in cost_cols or {"cost_lower_bound", "cost_upper_bound"}.issubset(cost_cols)
        l1_ok = {"stat_date", "sku_code", "sku_name", "units_sold", "paid_amount"}.issubset(ops_cols) and has_cost_estimate
        l2_missing = sorted(({"refund_amount", "ad_spend"} - ops_cols) | ({"platform_fee_rate", "shipping_cost_per_unit", "packaging_cost_per_unit"} - cost_cols))
        l2_ok = l1_ok and not l2_missing
        l3_missing = sorted(({"impressions", "clicks", "visitors", "paid_buyers", "current_inventory"} - ops_cols) | ({"lead_time_days", "min_allowed_price"} - cost_cols) | ({"manual_category"} - refund_cols))
        l3_ok = l2_ok and not l3_missing
        if l3_ok:
            return {"level": "L3", "available": ["利润", "推广", "退款", "库存", "限价"], "unavailable": [], "missing": []}
        if l2_ok:
            return {"level": "L2", "available": ["利润", "推广", "退款"], "unavailable": ["库存", "限价"], "missing": l3_missing}
        if l1_ok:
            return {"level": "L1", "available": ["基础利润"], "unavailable": ["贡献利润", "推广", "退款", "库存", "限价"], "missing": l2_missing + l3_missing}
        missing = sorted(({"stat_date", "sku_code", "sku_name", "units_sold", "paid_amount"} - ops_cols) | (set() if has_cost_estimate else {"unit_purchase_cost或cost_lower_bound+cost_upper_bound"}))
        return {"level": "blocked", "available": [], "unavailable": ["基础利润", "贡献利润", "完整诊断"], "missing": missing}

    def _validate_frame(self, file_type: str, filename: str, frame: pd.DataFrame) -> FileValidationSummary:
        spec = FILE_TYPES[file_type]
        issues: list[ValidationIssue] = []
        missing = [column for column in spec["required"] if column not in frame.columns]
        if missing:
            issues.append(
                ValidationIssue(
                    level="error",
                    file_type=file_type,
                    field=None,
                    message=f"缺少必填字段：{', '.join(missing)}",
                )
            )

        if frame.empty:
            issues.append(ValidationIssue(level="error", file_type=file_type, message="文件为空。"))

        date_range: tuple[str | None, str | None] = (None, None)
        date_field = spec["date"]
        if date_field in frame.columns and not frame.empty:
            parsed_dates = pd.to_datetime(frame[date_field], errors="coerce")
            invalid_rows = [int(i) + 2 for i, value in enumerate(parsed_dates.isna()) if value]
            if invalid_rows:
                issues.append(
                    ValidationIssue(
                        level="error",
                        file_type=file_type,
                        field=date_field,
                        message="日期格式错误。",
                        rows=invalid_rows[:30],
                    )
                )
            else:
                date_range = (str(parsed_dates.min().date()), str(parsed_dates.max().date()))

        for column in spec["numeric"]:
            if column not in frame.columns:
                continue
            parsed = pd.to_numeric(frame[column], errors="coerce")
            invalid = frame[column].notna() & parsed.isna()
            if invalid.any():
                issues.append(
                    ValidationIssue(
                        level="error",
                        file_type=file_type,
                        field=column,
                        message="金额或数值字段包含文本，无法计算。",
                        rows=[pos + 2 for pos, bad in enumerate(invalid.tolist()) if bad][:30],
                    )
                )
            negative = parsed.fillna(0) < 0
            if negative.any() and column not in {"confirmed_rebate_per_unit", "expected_rebate_per_unit"}:
                issues.append(
                    ValidationIssue(
                        level="error",
                        file_type=file_type,
                        field=column,
                        message="核心数值不能为负。",
                        rows=[pos + 2 for pos, bad in enumerate(negative.tolist()) if bad][:30],
                    )
                )

        duplicate_count = 0
        duplicate_keys = [key for key in spec["duplicate_keys"] if key in frame.columns]
        if duplicate_keys:
            duplicate_mask = frame.duplicated(subset=duplicate_keys, keep=False)
            duplicate_count = int(duplicate_mask.sum())
            if duplicate_count:
                issues.append(
                    ValidationIssue(
                        level="error",
                        file_type=file_type,
                        message=f"存在重复数据，重复键：{', '.join(duplicate_keys)}。",
                        rows=[pos + 2 for pos, bad in enumerate(duplicate_mask.tolist()) if bad][:30],
                    )
                )

        if file_type == "sku_costs" and {"cost_lower_bound", "cost_upper_bound"}.issubset(frame.columns):
            lower = pd.to_numeric(frame["cost_lower_bound"], errors="coerce")
            upper = pd.to_numeric(frame["cost_upper_bound"], errors="coerce")
            invalid_bounds = lower.notna() & upper.notna() & (lower > upper)
            if invalid_bounds.any():
                issues.append(
                    ValidationIssue(
                        level="error",
                        file_type=file_type,
                        field="cost_lower_bound",
                        message="成本区间上下限错误。",
                        rows=[pos + 2 for pos, bad in enumerate(invalid_bounds.tolist()) if bad][:30],
                    )
                )
        if file_type == "sku_costs":
            has_unit = pd.Series(False, index=frame.index)
            if "unit_purchase_cost" in frame.columns:
                has_unit = pd.to_numeric(frame["unit_purchase_cost"], errors="coerce").fillna(0).gt(0)
            has_range = pd.Series(False, index=frame.index)
            if {"cost_lower_bound", "cost_upper_bound"}.issubset(frame.columns):
                has_range = pd.to_numeric(frame["cost_lower_bound"], errors="coerce").fillna(0).gt(0) & pd.to_numeric(frame["cost_upper_bound"], errors="coerce").fillna(0).gt(0)
            if len(frame) and not (has_unit | has_range).all():
                issues.append(
                    ValidationIssue(
                        level="warning",
                        file_type=file_type,
                        field="unit_purchase_cost",
                        message="部分成本行缺少采购成本或成本区间，相关SKU利润会显示为无法计算。",
                        rows=[pos + 2 for pos, ok in enumerate((has_unit | has_range).tolist()) if not ok][:30],
                    )
                )

        if file_type == "sku_operations":
            for column, message in {
                "units_sold": "销售件数为0，相关SKU只能做有限分析。",
                "paid_amount": "实收金额为0，相关SKU收入与转化分析会降级。",
            }.items():
                if column in frame.columns:
                    zero_rows = pd.to_numeric(frame[column], errors="coerce").fillna(0) == 0
                    if zero_rows.any():
                        issues.append(
                            ValidationIssue(
                                level="warning",
                                file_type=file_type,
                                field=column,
                                message=message,
                                rows=[pos + 2 for pos, bad in enumerate(zero_rows.tolist()) if bad][:30],
                            )
                        )

        sku_count = 0
        sku_field = spec["sku"]
        if sku_field in frame.columns:
            sku_count = int(frame[sku_field].dropna().nunique())

        return FileValidationSummary(
            file_type=file_type,
            filename=filename,
            row_count=int(len(frame)),
            date_range=date_range,
            sku_count=sku_count,
            required_fields_ok=not missing,
            missing_fields=missing,
            duplicate_count=duplicate_count,
            issues=issues,
        )

    @staticmethod
    def _attach_issue(summaries: list[FileValidationSummary], file_type: str, issue: ValidationIssue) -> None:
        for summary in summaries:
            if summary.file_type == file_type:
                summary.issues.append(issue)
                if issue.level == "error":
                    summary.required_fields_ok = False
                return
