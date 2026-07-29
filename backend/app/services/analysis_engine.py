from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app import models
from app.services.cost_resolver import CostResolver
from app.services.rolling_window import RollingWindowScanner, WindowComparison
from app.services.rules import LIMIT_PRICE_CONVERSION_DECLINE_THRESHOLD, SEVERITY_SCORE, STRATEGY_SCORE_WEIGHTS
from app.services.strategy_library import STRATEGY_TEMPLATES, StrategyConstraintService


def f(value: Any, default: float = 0.0) -> float:
    try:
        if pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def f_none(value: Any) -> float | None:
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


class AnalysisEngineService:
    """Deterministic V0.1 engine.

    The original notebook references `merchlab.pipeline.AnalysisPipeline`, but that
    source package is not present in the provided files. This service keeps the
    same contract and follows TECHNICAL_SPEC.md without calling any LLM for math.
    """

    def __init__(self) -> None:
        self.scanner = RollingWindowScanner()
        self.cost_resolver = CostResolver()
        self.constraint_service = StrategyConstraintService()

    def run(self, db: Session, shop: models.Shop, run: models.AnalysisRun) -> models.AnalysisRun:
        run.status = "running"
        run.started_at = datetime.utcnow()
        db.commit()
        try:
            filters = {"shop_id": shop.id, "tenant_id": shop.tenant_id}
            if run.upload_batch_id:
                filters["upload_batch_id"] = run.upload_batch_id
            ops = self._records_to_frame(db.query(models.SkuDailyMetric).filter_by(**filters).all())
            costs = self._records_to_frame(db.query(models.SkuCost).filter_by(**filters).all())
            refunds = self._records_to_frame(db.query(models.RefundEvent).filter_by(**filters).all())
            if ops.empty or costs.empty:
                raise ValueError("缺少SKU经营汇总或成本数据，无法启动经营分析。")

            daily_metrics = self._calculate_daily_metrics(ops, costs)
            sku_summary = self._build_sku_summary(daily_metrics, costs)
            diagnoses = self._detect_diagnoses(daily_metrics, sku_summary, costs, refunds)
            strategies = self._build_strategies(diagnoses, costs)
            dashboard = self._build_dashboard(shop, run, daily_metrics, sku_summary, diagnoses, strategies)

            self._replace_analysis_outputs(db, shop, run.id, sku_summary, diagnoses, strategies)
            run.status = "succeeded"
            run.completed_at = datetime.utcnow()
            run.summary = dashboard
            shop.status = "analyzed"
            db.commit()
            return run
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            run = db.merge(run)
            shop = db.merge(shop)
            run.status = "failed"
            run.error_step = "analysis_engine"
            run.error_message = str(exc)
            run.completed_at = datetime.utcnow()
            shop.status = "analysis_failed"
            db.commit()
            return run

    @staticmethod
    def _records_to_frame(rows) -> pd.DataFrame:
        return pd.DataFrame([row.raw for row in rows])

    def _calculate_daily_metrics(self, ops: pd.DataFrame, costs: pd.DataFrame) -> pd.DataFrame:
        completeness_level = self._infer_completeness(ops, costs)
        data = self.cost_resolver.resolve_daily_costs(ops, costs)
        data["stat_date"] = pd.to_datetime(data["stat_date"], errors="coerce")
        nullable_cost_columns = {
            "product_cost_estimated_unit",
            "product_cost_low_unit",
            "product_cost_high_unit",
        }
        for column in [
            "paid_amount",
            "platform_subsidy_amount",
            "refund_amount",
            "units_sold",
            "ad_spend",
            "ad_attributed_sales",
            "current_inventory",
            "merchant_discount_amount",
            "order_count",
            "visitors",
            "paid_buyers",
            "clicks",
            "impressions",
            "product_cost_estimated_unit",
            "product_cost_low_unit",
            "product_cost_high_unit",
            "packaging_cost_per_unit",
            "shipping_cost_per_unit",
            "platform_fee_rate",
            "other_variable_cost_per_unit",
            "confirmed_rebate_per_unit",
            "expected_rebate_per_unit",
            "min_allowed_price",
            "lead_time_days",
            "sales_limit_price",
        ]:
            if column not in data.columns:
                data[column] = pd.NA if column in nullable_cost_columns else 0
            data[column] = pd.to_numeric(data[column], errors="coerce")
            if column not in nullable_cost_columns:
                data[column] = data[column].fillna(0)
        if "profit_status" not in data.columns:
            data["profit_status"] = "calculated"
        data.loc[data["product_cost_estimated_unit"].isna(), "profit_status"] = "cost_missing"

        data["net_sales_revenue"] = data["paid_amount"] + data["platform_subsidy_amount"] - data["refund_amount"]
        data["product_cost"] = data["units_sold"] * data["product_cost_estimated_unit"]
        data["product_cost_low"] = data["units_sold"] * data["product_cost_low_unit"]
        data["product_cost_high"] = data["units_sold"] * data["product_cost_high_unit"]
        data["gross_profit"] = data["net_sales_revenue"] - data["product_cost"]
        data["packaging_cost"] = data["units_sold"] * data["packaging_cost_per_unit"]
        data["shipping_cost"] = data["units_sold"] * data["shipping_cost_per_unit"]
        data["platform_fee"] = (data["paid_amount"] + data["platform_subsidy_amount"]) * data["platform_fee_rate"]
        data["other_variable_cost"] = data["units_sold"] * data["other_variable_cost_per_unit"]
        data["confirmed_rebate"] = data["units_sold"] * data["confirmed_rebate_per_unit"]
        data["expected_rebate"] = data["units_sold"] * data["expected_rebate_per_unit"]
        data["contribution_profit"] = (
            data["net_sales_revenue"]
            - data["product_cost"]
            - data["packaging_cost"]
            - data["shipping_cost"]
            - data["platform_fee"]
            - data["other_variable_cost"]
            - data["ad_spend"]
            + data["confirmed_rebate"]
        )
        shared_costs = data["packaging_cost"] + data["shipping_cost"] + data["platform_fee"] + data["other_variable_cost"] + data["ad_spend"]
        data["contribution_profit_lower"] = data["net_sales_revenue"] - data["product_cost_high"] - shared_costs + data["confirmed_rebate"]
        data["contribution_profit_upper"] = data["net_sales_revenue"] - data["product_cost_low"] - shared_costs + data["confirmed_rebate"]
        data["expected_contribution_profit"] = data["contribution_profit"] + data["expected_rebate"]
        data["contribution_margin"] = data["contribution_profit"] / data["net_sales_revenue"].replace(0, pd.NA)
        data["contribution_margin_lower"] = data["contribution_profit_lower"] / data["net_sales_revenue"].replace(0, pd.NA)
        data["contribution_margin_upper"] = data["contribution_profit_upper"] / data["net_sales_revenue"].replace(0, pd.NA)
        data["unit_contribution_profit"] = data["contribution_profit"] / data["units_sold"].replace(0, pd.NA)
        data["ad_roas"] = data["ad_attributed_sales"] / data["ad_spend"].replace(0, pd.NA)
        data["refund_loss_rate"] = data["refund_amount"] / (data["paid_amount"] + data["platform_subsidy_amount"]).replace(0, pd.NA)
        data["visitor_conversion_rate"] = data["paid_buyers"] / data["visitors"].replace(0, pd.NA)
        data["avg_selling_price"] = data["paid_amount"] / data["units_sold"].replace(0, pd.NA)
        data["gross_margin"] = data["gross_profit"] / data["net_sales_revenue"].replace(0, pd.NA)
        data["unit_gross_profit"] = data["gross_profit"] / data["units_sold"].replace(0, pd.NA)
        non_contribution_mask = (data["profit_status"] == "cost_missing") | (completeness_level == "L1")
        profit_columns = [
            "contribution_profit",
            "contribution_profit_lower",
            "contribution_profit_upper",
            "expected_contribution_profit",
            "contribution_margin",
            "contribution_margin_lower",
            "contribution_margin_upper",
            "unit_contribution_profit",
        ]
        data.loc[non_contribution_mask, profit_columns] = pd.NA
        if completeness_level == "L1":
            data.loc[data["profit_status"] != "cost_missing", "profit_status"] = "basic_profit_only"
        data.attrs["completeness_level"] = completeness_level
        data.attrs["available_rules"] = self._available_rules_for_level(completeness_level)
        return data

    @staticmethod
    def _infer_completeness(ops: pd.DataFrame, costs: pd.DataFrame) -> str:
        ops_cols = set(ops.columns)
        cost_cols = set(costs.columns)
        has_cost_estimate = "unit_purchase_cost" in cost_cols or {"cost_lower_bound", "cost_upper_bound"}.issubset(cost_cols)
        l1_ok = {"stat_date", "sku_code", "sku_name", "units_sold", "paid_amount"}.issubset(ops_cols) and has_cost_estimate
        l2_missing = ({"refund_amount", "ad_spend"} - ops_cols) | ({"platform_fee_rate", "shipping_cost_per_unit", "packaging_cost_per_unit"} - cost_cols)
        l3_missing = ({"impressions", "clicks", "visitors", "paid_buyers", "current_inventory"} - ops_cols) | ({"lead_time_days", "min_allowed_price"} - cost_cols)
        if l1_ok and not l2_missing and not l3_missing:
            return "L3"
        if l1_ok and not l2_missing:
            return "L2"
        if l1_ok:
            return "L1"
        return "blocked"

    @staticmethod
    def _available_rules_for_level(level: str) -> set[str]:
        if level == "L3":
            return {"R001", "R002", "R003", "R004", "R006", "R007", "R008", "R009"}
        if level == "L2":
            return {"R001", "R002", "R003", "R004", "R006"}
        return set()

    def _build_sku_summary(self, daily: pd.DataFrame, costs: pd.DataFrame) -> pd.DataFrame:
        grouped = daily.groupby(["sku_code"], as_index=False).agg(
            sku_name=("sku_name", "last"),
            units_sold=("units_sold", "sum"),
            order_count=("order_count", "sum"),
            net_sales_revenue=("net_sales_revenue", "sum"),
            paid_amount=("paid_amount", "sum"),
            platform_subsidy_amount=("platform_subsidy_amount", "sum"),
            ad_spend=("ad_spend", "sum"),
            ad_attributed_sales=("ad_attributed_sales", "sum"),
            refund_amount=("refund_amount", "sum"),
            product_cost=("product_cost", "sum"),
            gross_profit=("gross_profit", lambda value: value.sum(min_count=1)),
            packaging_cost=("packaging_cost", "sum"),
            shipping_cost=("shipping_cost", "sum"),
            platform_fee=("platform_fee", "sum"),
            contribution_profit=("contribution_profit", lambda value: value.sum(min_count=1)),
            contribution_profit_lower=("contribution_profit_lower", lambda value: value.sum(min_count=1)),
            contribution_profit_upper=("contribution_profit_upper", lambda value: value.sum(min_count=1)),
            expected_contribution_profit=("expected_contribution_profit", lambda value: value.sum(min_count=1)),
            current_inventory=("current_inventory", "last"),
            lead_time_days=("lead_time_days", "last"),
            min_allowed_price=("min_allowed_price", "last"),
            avg_selling_price=("avg_selling_price", "mean"),
            last_stat_date=("stat_date", "max"),
        )
        grouped["gross_margin"] = grouped["gross_profit"] / grouped["net_sales_revenue"].replace(0, pd.NA)
        grouped["unit_gross_profit"] = grouped["gross_profit"] / grouped["units_sold"].replace(0, pd.NA)
        grouped["contribution_margin"] = grouped["contribution_profit"] / grouped["net_sales_revenue"].replace(0, pd.NA)
        grouped["contribution_margin_lower"] = grouped["contribution_profit_lower"] / grouped["net_sales_revenue"].replace(0, pd.NA)
        grouped["contribution_margin_upper"] = grouped["contribution_profit_upper"] / grouped["net_sales_revenue"].replace(0, pd.NA)
        grouped["unit_contribution_profit"] = grouped["contribution_profit"] / grouped["units_sold"].replace(0, pd.NA)
        grouped["ad_roas"] = grouped["ad_attributed_sales"] / grouped["ad_spend"].replace(0, pd.NA)
        grouped["refund_loss_rate"] = grouped["refund_amount"] / (grouped["paid_amount"] + grouped["platform_subsidy_amount"]).replace(0, pd.NA)
        grouped["daily_units_sold"] = grouped["units_sold"] / max(int(daily["stat_date"].nunique()), 1)
        grouped["inventory_days"] = grouped["current_inventory"] / grouped["daily_units_sold"].replace(0, pd.NA)
        confidence = daily.groupby("sku_code")["cost_confidence"].agg(lambda values: "low" if "low" in set(values) or "missing" in set(values) else ("medium" if "medium" in set(values) else "high"))
        grouped["cost_confidence"] = grouped["sku_code"].map(confidence).fillna("missing")
        profit_status = daily.groupby("sku_code")["profit_status"].agg(lambda values: "cost_missing" if "cost_missing" in set(values) else "basic_profit_only" if "basic_profit_only" in set(values) else "calculated")
        grouped["profit_status"] = grouped["sku_code"].map(profit_status).fillna("cost_missing")

        units_quantile = grouped["units_sold"].quantile(0.6)
        segments = []
        risks = []
        for _, row in grouped.iterrows():
            status = row.get("profit_status")
            profit_missing = status == "cost_missing" or row.get("cost_confidence") == "missing"
            if profit_missing:
                segments.append("成本缺失")
                risks.append("成本缺失")
            elif status == "basic_profit_only":
                if row["gross_profit"] < 0 and row["units_sold"] >= units_quantile:
                    segments.append("高销量低毛利")
                    risks.append("基础毛利风险")
                elif row["gross_margin"] >= 0.2:
                    segments.append("基础毛利型")
                    risks.append("无明显风险")
                else:
                    segments.append("基础观察型")
                    risks.append("待补充贡献成本")
            elif row["contribution_profit"] < 0 and row["units_sold"] >= units_quantile:
                segments.append("高销量亏损")
                risks.append("利润风险")
            elif row["inventory_days"] > 90:
                segments.append("库存积压")
                risks.append("库存风险")
            elif row["inventory_days"] < row["lead_time_days"] * 1.2:
                segments.append("缺货风险")
                risks.append("库存风险")
            elif row["contribution_margin"] >= 0.2:
                segments.append("利润型")
                risks.append("无明显风险")
            else:
                segments.append("观察型")
                risks.append("效率风险")
        grouped["sku_segment"] = segments
        grouped["risk_type"] = risks
        fill_columns = [
            "units_sold",
            "order_count",
            "net_sales_revenue",
            "paid_amount",
            "platform_subsidy_amount",
            "ad_spend",
            "ad_attributed_sales",
            "refund_amount",
            "product_cost",
            "gross_profit",
            "gross_margin",
            "unit_gross_profit",
            "packaging_cost",
            "shipping_cost",
            "platform_fee",
            "current_inventory",
            "lead_time_days",
            "min_allowed_price",
            "avg_selling_price",
            "ad_roas",
            "refund_loss_rate",
            "daily_units_sold",
            "inventory_days",
        ]
        for column in fill_columns:
            if column in grouped.columns:
                grouped[column] = grouped[column].fillna(0)
        return grouped

    def _detect_diagnoses(self, daily: pd.DataFrame, sku_summary: pd.DataFrame, costs: pd.DataFrame, refunds: pd.DataFrame) -> list[dict]:
        diagnoses: list[dict] = []
        available_rules = daily.attrs.get("available_rules", {"R001", "R002", "R003", "R004", "R006", "R007", "R008", "R009"})
        if "R001" in available_rules:
            diagnoses.extend(self._detect_sales_up_profit_down(daily))
        if "R002" in available_rules:
            diagnoses.extend(self._detect_high_volume_loss(sku_summary, self._period_label(daily)))
        if "R003" in available_rules:
            diagnoses.extend(self._detect_ad_efficiency(daily))
        if "R004" in available_rules:
            diagnoses.extend(self._detect_refund_abnormal(daily, refunds))
        if "R006" in available_rules:
            diagnoses.extend(self._detect_discount_profit_risk(daily))
        if "R007" in available_rules or "R008" in available_rules:
            diagnoses.extend(self._detect_inventory_risks(sku_summary, available_rules))
        if "R009" in available_rules:
            diagnoses.extend(self._detect_limit_price_conversion(daily, costs))
        context_by_sku = sku_summary.set_index("sku_code").to_dict(orient="index") if not sku_summary.empty else {}
        for item in diagnoses:
            item["sku_context"] = context_by_sku.get(item["sku_code"], {})
        order = {"高": 0, "中高": 1, "中": 2}
        return sorted(diagnoses, key=lambda item: (order.get(item["severity"], 3), item["sku_code"], item["rule_id"]))

    @staticmethod
    def _period_label(frame: pd.DataFrame) -> str:
        dates = pd.to_datetime(frame["stat_date"], errors="coerce").dropna()
        if dates.empty:
            return "无有效日期"
        return f"{dates.min().date()}至{dates.max().date()}"

    @staticmethod
    def _change(current: float, previous: float) -> float:
        if previous == 0:
            return 0.0
        return (current - previous) / abs(previous)

    @staticmethod
    def _has_calculated_profit(frame: pd.DataFrame) -> bool:
        return not frame.empty and bool((frame.get("profit_status") == "calculated").any()) and frame["contribution_profit"].notna().any()

    def _detect_sales_up_profit_down(self, daily: pd.DataFrame) -> list[dict]:
        out = []
        for sku in daily["sku_code"].unique():
            if not self._has_calculated_profit(daily[daily["sku_code"] == sku]):
                continue
            best: tuple[float, WindowComparison, float, float, float] | None = None
            for window in self.scanner.scan(daily, sku, window_days=8, minimum_rows=6):
                current, previous = window.current_frame, window.previous_frame
                revenue_change = self._change(current["net_sales_revenue"].sum(), previous["net_sales_revenue"].sum())
                profit_change = self._change(current["contribution_profit"].sum(), previous["contribution_profit"].sum())
                ad_change = self._change(current["ad_spend"].sum(), previous["ad_spend"].sum())
                if revenue_change >= 0.1 and profit_change <= -0.1:
                    score = abs(profit_change) + revenue_change
                    if best is None or score > best[0]:
                        best = (score, window, revenue_change, profit_change, ad_change)
            if best is None:
                continue
            _, window, revenue_change, profit_change, ad_change = best
            out.append(self._diagnosis(
                "R001", sku, "GMV增长但利润下降", "高", window.label,
                "大促扩量带来销售增长，但优惠和推广成本增长更快，贡献利润较前一周期下降。",
                [f"净销售收入较前一周期变化 {revenue_change:.1%}", f"推广费用较前一周期变化 {ad_change:.1%}", f"贡献利润较前一周期变化 {profit_change:.1%}"],
                ["促销扩量后广告和优惠成本抬升", "GMV增长没有转化为贡献利润增长"],
                ["缩小高成本推广范围", "降低商家券力度", "保留高转化流量并跟踪单件贡献利润"],
                confidence=0.86,
            ))
        return out

    def _detect_high_volume_loss(self, summary: pd.DataFrame, period_label: str) -> list[dict]:
        units_threshold = summary["units_sold"].quantile(0.6)
        out = []
        for _, row in summary.iterrows():
            if row.get("profit_status") == "calculated" and row["units_sold"] >= units_threshold and row["contribution_profit"] < 0:
                out.append(self._diagnosis(
                    "R002", row["sku_code"], "高销量但贡献利润为负", "高", period_label,
                    "SKU销量较高，但采购、物流和推广成本共同导致贡献利润为负。",
                    [f"销售件数 {row['units_sold']:.0f} 件", f"贡献利润 {row['contribution_profit']:.2f} 元", f"贡献利润率 {row['contribution_margin']:.1%}", f"成本置信度 {row.get('cost_confidence', 'unknown')}"],
                    ["采购成本、履约成本或推广成本过高", "平台ROI没有覆盖完整成本口径"],
                    ["暂停继续扩量", "重新谈判采购和物流成本", "在限价允许范围内测试组合装或提高客单价"],
                    confidence=0.92,
                ))
        return out

    def _detect_ad_efficiency(self, daily: pd.DataFrame) -> list[dict]:
        out = []
        for sku in daily["sku_code"].unique():
            if not self._has_calculated_profit(daily[daily["sku_code"] == sku]):
                continue
            best: tuple[float, WindowComparison, float, float, float, float] | None = None
            for window in self.scanner.scan(daily, sku, window_days=8, minimum_rows=6):
                current, previous = window.current_frame, window.previous_frame
                cur_roas = current["ad_attributed_sales"].sum() / max(current["ad_spend"].sum(), 1)
                prev_roas = previous["ad_attributed_sales"].sum() / max(previous["ad_spend"].sum(), 1)
                roas_change = self._change(cur_roas, prev_roas)
                ad_change = self._change(current["ad_spend"].sum(), previous["ad_spend"].sum())
                cur_margin = current["contribution_profit"].sum(skipna=True) / max(current["net_sales_revenue"].sum(), 1)
                prev_margin = previous["contribution_profit"].sum(skipna=True) / max(previous["net_sales_revenue"].sum(), 1)
                if roas_change <= -0.25 and ad_change >= 0.25:
                    score = abs(roas_change) + ad_change
                    if best is None or score > best[0]:
                        best = (score, window, roas_change, ad_change, cur_margin, prev_margin)
            if best is None:
                continue
            _, window, roas_change, ad_change, cur_margin, prev_margin = best
            current, previous = window.current_frame, window.previous_frame
            cur_roas = current["ad_attributed_sales"].sum() / max(current["ad_spend"].sum(), 1)
            prev_roas = previous["ad_attributed_sales"].sum() / max(previous["ad_spend"].sum(), 1)
            out.append(self._diagnosis(
                "R003", sku, "推广边际收益下降", "中高", window.label,
                "推广费用显著增长，但广告归因成交增长不足，ROAS明显下降。",
                [f"推广费用较前一周期变化 {ad_change:.1%}", f"ROAS由 {prev_roas:.2f} 降至 {cur_roas:.2f}", f"贡献利润率由 {prev_margin:.1%} 变为 {cur_margin:.1%}"],
                ["推广扩量但广告归因成交未同步增长", "素材或关键词进入低效流量"],
                ["回退低效计划", "按关键词或素材拆分小预算实验", "以贡献利润而非平台ROAS作为护栏指标"],
                confidence=0.82,
            ))
        return out

    def _detect_refund_abnormal(self, daily: pd.DataFrame, refunds: pd.DataFrame) -> list[dict]:
        out = []
        refund_frame = refunds.copy()
        if not refund_frame.empty and "event_date" in refund_frame.columns:
            refund_frame["event_date"] = pd.to_datetime(refund_frame["event_date"], errors="coerce")
        for sku in daily["sku_code"].unique():
            best: tuple[float, WindowComparison, float, float] | None = None
            for window in self.scanner.scan(daily, sku, window_days=10, minimum_rows=7):
                current, previous = window.current_frame, window.previous_frame
                cur_loss = current["refund_amount"].sum() / max((current["paid_amount"] + current["platform_subsidy_amount"]).sum(), 1)
                prev_loss = previous["refund_amount"].sum() / max((previous["paid_amount"] + previous["platform_subsidy_amount"]).sum(), 1)
                if cur_loss >= prev_loss * 2 and cur_loss - prev_loss >= 0.02:
                    score = (cur_loss - prev_loss) + cur_loss
                    if best is None or score > best[0]:
                        best = (score, window, cur_loss, prev_loss)
            if best is None:
                continue
            _, window, cur_loss, prev_loss = best
            current = window.current_frame
            topics = []
            if not refund_frame.empty and "manual_category" in refund_frame.columns:
                subset = refund_frame[
                    (refund_frame["sku_code"].astype(str) == str(sku))
                    & (refund_frame["event_date"] >= window.current_start)
                    & (refund_frame["event_date"] <= window.current_end)
                ]
                topics = list(subset["manual_category"].dropna().value_counts().head(2).index)
            out.append(self._diagnosis(
                "R004", sku, "退款率异常上升", "高", window.label,
                "退款损失率显著上升，退款文本集中在可归因售后问题。",
                [f"退款损失率由 {prev_loss:.1%} 升至 {cur_loss:.1%}", f"主要退款分类：{'、'.join(topics) or '待分类'}", f"异常期退款金额 {current['refund_amount'].sum():.2f} 元"],
                ["规格认知、商品质量或包装履约问题导致退款上升"],
                ["优先调整主图规格说明", "优化详情页尺寸对比", "开展7天退款率前后对比实验"],
                confidence=0.84,
            ))
        return out

    def _detect_discount_profit_risk(self, daily: pd.DataFrame) -> list[dict]:
        out = []
        for sku in daily["sku_code"].unique():
            if not self._has_calculated_profit(daily[daily["sku_code"] == sku]):
                continue
            best: tuple[float, WindowComparison, float, float, float] | None = None
            for window in self.scanner.scan(daily, sku, window_days=5, minimum_rows=4):
                current, previous = window.current_frame, window.previous_frame
                units_change = self._change(current["units_sold"].sum(), previous["units_sold"].sum())
                profit_change = self._change(current["contribution_profit"].sum(), previous["contribution_profit"].sum())
                cur_unit_profit = current["contribution_profit"].sum(skipna=True) / max(current["units_sold"].sum(), 1)
                prev_unit_profit = previous["contribution_profit"].sum(skipna=True) / max(previous["units_sold"].sum(), 1)
                unit_change = self._change(cur_unit_profit, prev_unit_profit)
                if units_change >= 0.1 and unit_change <= -0.2 and profit_change <= -0.2:
                    score = units_change + abs(unit_change) + abs(profit_change)
                    if best is None or score > best[0]:
                        best = (score, window, units_change, profit_change, unit_change)
            if best is None:
                continue
            _, window, units_change, profit_change, unit_change = best
            out.append(self._diagnosis(
                "R006", sku, "优惠活动订单增长但单件利润转负", "中高", window.label,
                "优惠活动提高订单量，但商家优惠和推广费用使活动期贡献利润显著恶化。",
                [f"销售件数较前一周期变化 {units_change:.1%}", f"贡献利润较前一周期变化 {profit_change:.1%}", f"单件贡献利润变化 {unit_change:.1%}"],
                ["优惠承担比例过高", "活动吸引低利润订单"],
                ["缩短活动周期", "降低商家承担优惠", "将试用装与高毛利商品做关联销售"],
                confidence=0.78,
            ))
        return out

    def _detect_inventory_risks(self, summary: pd.DataFrame, available_rules: set[str]) -> list[dict]:
        out = []
        max_date = None
        if "last_stat_date" in summary.columns:
            max_date = pd.to_datetime(summary["last_stat_date"], errors="coerce").max()
        window = str(max_date.date()) if pd.notna(max_date) else "数据最新日期"
        for _, row in summary.iterrows():
            if "R007" in available_rules and row["inventory_days"] > 90:
                out.append(self._diagnosis(
                    "R007", row["sku_code"], "库存积压", "中高", window,
                    "月末库存远高于当前销售速度对应的合理库存，资金占用风险较高。",
                    [f"月末库存 {row['current_inventory']:.0f} 件", f"日均销售 {row['daily_units_sold']:.1f} 件", f"库存可售天数 {row['inventory_days']:.1f} 天"],
                    ["销量偏低而库存过高", "补货节奏没有跟随真实销售速度调整"],
                    ["暂停补货", "测试组合销售和关联销售", "开展限定库存清理活动并保护贡献利润"],
                    confidence=0.9,
                ))
            if "R008" in available_rules and row["inventory_days"] < row["lead_time_days"] * 1.2:
                out.append(self._diagnosis(
                    "R008", row["sku_code"], "缺货风险", "高", window,
                    "月末可售库存低于采购提前期内的预计需求，存在断货风险。",
                    [f"月末库存 {row['current_inventory']:.0f} 件", f"日均销售 {row['daily_units_sold']:.1f} 件", f"采购提前期 {row['lead_time_days']:.0f} 天"],
                    ["销量稳定但库存低于采购提前期需求"],
                    ["立即评估补货", "到货前限制低利润流量", "优先保障自然流量和高利润订单"],
                    confidence=0.9,
                ))
        return out

    def _detect_limit_price_conversion(self, daily: pd.DataFrame, costs: pd.DataFrame) -> list[dict]:
        out = []
        for sku in daily["sku_code"].unique():
            sku_frame = daily[daily["sku_code"] == sku]
            min_allowed = float(sku_frame["min_allowed_price"].max() or 0)
            if min_allowed <= 0:
                continue
            best: tuple[float, WindowComparison, float] | None = None
            for window in self.scanner.scan(daily, sku, window_days=8, minimum_rows=6):
                current, previous = window.current_frame, window.previous_frame
                near_limit = current["avg_selling_price"].mean() <= min_allowed * 1.04
                cur_conv = current["paid_buyers"].sum() / max(current["visitors"].sum(), 1)
                prev_conv = previous["paid_buyers"].sum() / max(previous["visitors"].sum(), 1)
                conv_change = self._change(cur_conv, prev_conv)
                if near_limit and conv_change <= -LIMIT_PRICE_CONVERSION_DECLINE_THRESHOLD:
                    score = abs(conv_change)
                    if best is None or score > best[0]:
                        best = (score, window, conv_change)
            if best is None:
                continue
            _, window, conv_change = best
            out.append(self._diagnosis(
                "R009", sku, "限价商品转化下降", "中高", window.label,
                "成交价已接近最低限价，继续降价不可作为默认建议，但转化率出现明显下降。",
                [f"成交价距离最低限价≤4%", f"访客支付转化率变化 {conv_change:.1%}", f"最低允许售价 {min_allowed:.2f} 元"],
                ["限价约束下价格策略空间不足", "需要从内容、流量和组合策略寻找增量"],
                ["优化主图和详情页", "调整流量渠道分配", "测试赠品、套装或关联销售"],
                confidence=0.76,
            ))
        return out

    def _diagnosis(self, rule_id, sku, title, severity, window, observation, evidence, causes, actions, confidence):
        return {
            "rule_id": rule_id,
            "sku_code": sku,
            "title": title,
            "severity": severity,
            "analysis_window": window,
            "observation": observation,
            "impact": f"严重程度：{severity}；分析窗口：{window}",
            "evidence": evidence,
            "possible_causes": causes,
            "uncertainty": "该结果来自确定性规则和模拟/上传数据；真实场景仍需核对平台口径、活动变更与竞争环境。趋势规则识别相关变化，不代表因果结论。",
            "recommended_actions": actions,
            "confidence": confidence,
            "experiment_template": {
                "method": "before_after",
                "core_metric": "贡献利润",
                "guardrail_metric": "退款损失率",
                "stop_condition": "贡献利润连续3天低于基线且退款损失率上升超过2个百分点",
            },
        }

    def _build_strategies(self, diagnoses: list[dict], costs: pd.DataFrame) -> list[dict]:
        strategies = []
        for diagnosis in diagnoses:
            sku = diagnosis["sku_code"]
            rule = diagnosis["rule_id"]
            templates = STRATEGY_TEMPLATES.get(rule, [])
            sku_context = diagnosis.get("sku_context", {})
            for template in templates:
                constraint = self.constraint_service.evaluate(template, sku_context)
                expected = template.expected_impact
                confidence = round(diagnosis["confidence"] * 100, 1)
                risk_penalty = template.base_risk
                score = (
                    expected * STRATEGY_SCORE_WEIGHTS["expected_profit_impact"]
                    + SEVERITY_SCORE.get(diagnosis["severity"], 55) * STRATEGY_SCORE_WEIGHTS["severity"]
                    + confidence * STRATEGY_SCORE_WEIGHTS["data_confidence"]
                    + template.feasibility * STRATEGY_SCORE_WEIGHTS["feasibility"]
                    + template.speed * STRATEGY_SCORE_WEIGHTS["speed"]
                    + constraint.fit_score * STRATEGY_SCORE_WEIGHTS["constraint_fit"]
                    - risk_penalty
                )
                strategies.append({
                    "diagnosis_rule_id": rule,
                    "sku_code": sku,
                    "strategy_code": template.strategy_code,
                    "action_type": template.action_type,
                    "issue_type": diagnosis["title"],
                    "strategy_name": template.name,
                    "priority_score": round(score, 1),
                    "expected_impact": expected,
                    "estimated_profit_impact_lower": None,
                    "estimated_profit_impact_upper": None,
                    "data_confidence": confidence,
                    "feasibility": template.feasibility,
                    "speed": template.speed,
                    "risk_penalty": risk_penalty,
                    "constraint_fit": constraint.fit_score,
                    "is_disabled": constraint.is_disabled,
                    "disabled_reason": constraint.reason,
                    "reason": template.description,
                    "recommended_action": template.description,
                    "recommended_experiment_method": template.recommended_experiment_method,
                })
        return sorted(strategies, key=lambda item: item["priority_score"], reverse=True)

    def _build_dashboard(self, shop, run, daily, summary, diagnoses, strategies):
        period = {
            "start": str(daily["stat_date"].min().date()),
            "end": str(daily["stat_date"].max().date()),
        }
        completeness_level = str(daily.attrs.get("completeness_level", "L3"))
        profit_metric_mode = "gross_profit" if completeness_level == "L1" else "contribution_profit"
        gross_profit_total = summary["gross_profit"].sum(skipna=True)
        gross_revenue = summary.loc[summary["gross_profit"].notna(), "net_sales_revenue"].sum()
        contribution_profit_total = summary["contribution_profit"].sum(skipna=True)
        contribution_revenue = summary.loc[summary["contribution_profit"].notna(), "net_sales_revenue"].sum()
        kpis = {
            "net_sales_revenue": round(float(summary["net_sales_revenue"].sum()), 2),
            "gross_profit": round(float(gross_profit_total), 2),
            "gross_margin": round(float(gross_profit_total / max(gross_revenue, 1)), 4),
            "contribution_profit": None if profit_metric_mode == "gross_profit" else round(float(contribution_profit_total), 2),
            "contribution_margin": None if profit_metric_mode == "gross_profit" else round(float(contribution_profit_total / max(contribution_revenue, 1)), 4),
            "ad_spend": round(float(summary["ad_spend"].sum()), 2),
            "refund_amount": round(float(summary["refund_amount"].sum()), 2),
            "order_count": int(summary["order_count"].sum()),
            "loss_sku_count": int((summary["contribution_profit"].fillna(0) < 0).sum()),
            "inventory_risk_sku_count": int(((summary["inventory_days"] > 90) | (summary["inventory_days"] < summary["lead_time_days"] * 1.2)).sum()),
        }
        trend = daily.groupby("stat_date", as_index=False).agg(
            net_sales_revenue=("net_sales_revenue", "sum"),
            gross_profit=("gross_profit", lambda value: value.sum(min_count=1)),
            contribution_profit=("contribution_profit", lambda value: value.sum(min_count=1)),
            ad_spend=("ad_spend", "sum"),
            refund_amount=("refund_amount", "sum"),
            order_count=("order_count", "sum"),
        )
        public_diagnoses = [{key: self._json_value(value) for key, value in item.items() if key != "sku_context"} for item in diagnoses[:5]]
        public_strategies = [{key: self._json_value(value) for key, value in item.items()} for item in strategies[:5]]
        return {
            "shop_id": shop.id,
            "analysis_id": run.id,
            "upload_batch_id": run.upload_batch_id,
            "is_demo": shop.is_demo,
            "completeness_level": completeness_level,
            "profit_metric_mode": profit_metric_mode,
            "period": period,
            "kpis": kpis,
            "trend": trend.assign(stat_date=trend["stat_date"].dt.strftime("%Y-%m-%d")).to_dict(orient="records"),
            "high_priority_issues": public_diagnoses,
            "recommended_actions": public_strategies,
        }

    def _replace_analysis_outputs(self, db: Session, shop: models.Shop, run_id: str, summary: pd.DataFrame, diagnoses: list[dict], strategies: list[dict]) -> None:
        shop_id = shop.id
        for model in (models.SkuAnalysisResult, models.Diagnosis, models.StrategyCandidate):
            db.query(model).filter_by(shop_id=shop_id, tenant_id=shop.tenant_id).delete()
        db.flush()

        diagnosis_by_key: dict[tuple[str, str], str] = {}
        for item in diagnoses:
            diagnosis_payload = {key: value for key, value in item.items() if key != "sku_context"}
            record = models.Diagnosis(shop_id=shop_id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, analysis_run_id=run_id, **diagnosis_payload)
            db.add(record)
            db.flush()
            diagnosis_by_key[(item["rule_id"], item["sku_code"])] = record.id

        for _, row in summary.iterrows():
            raw = {key: self._json_value(value) for key, value in row.to_dict().items()}
            db.add(models.SkuAnalysisResult(
                shop_id=shop_id,
                tenant_id=shop.tenant_id,
                merchant_id=shop.merchant_id,
                analysis_run_id=run_id,
                sku_code=str(row["sku_code"]),
                sku_name=str(row["sku_name"]),
                net_sales_revenue=f(row["net_sales_revenue"]),
                gross_profit=f_none(row.get("gross_profit")),
                gross_margin=f_none(row.get("gross_margin")),
                unit_gross_profit=f_none(row.get("unit_gross_profit")),
                contribution_profit=f_none(row["contribution_profit"]),
                contribution_profit_lower=f_none(row.get("contribution_profit_lower")),
                contribution_profit_upper=f_none(row.get("contribution_profit_upper")),
                contribution_margin=f_none(row["contribution_margin"]),
                contribution_margin_lower=f_none(row.get("contribution_margin_lower")),
                contribution_margin_upper=f_none(row.get("contribution_margin_upper")),
                unit_contribution_profit=f_none(row["unit_contribution_profit"]),
                ad_roas=f(row["ad_roas"]),
                refund_loss_rate=f(row["refund_loss_rate"]),
                inventory_days=f(row["inventory_days"]),
                sku_segment=str(row["sku_segment"]),
                risk_type=str(row["risk_type"]),
                cost_confidence=str(row.get("cost_confidence", "high")),
                profit_status=str(row.get("profit_status", "calculated")),
                raw=raw,
            ))

        for item in strategies:
            diagnosis_id = diagnosis_by_key.get((item["diagnosis_rule_id"], item["sku_code"]))
            db.add(models.StrategyCandidate(
                shop_id=shop_id,
                tenant_id=shop.tenant_id,
                merchant_id=shop.merchant_id,
                analysis_run_id=run_id,
                diagnosis_id=diagnosis_id,
                sku_code=item["sku_code"],
                strategy_code=item["strategy_code"],
                action_type=item["action_type"],
                issue_type=item["issue_type"],
                strategy_name=item["strategy_name"],
                priority_score=item["priority_score"],
                expected_impact=item["expected_impact"],
                estimated_profit_impact_lower=item["estimated_profit_impact_lower"],
                estimated_profit_impact_upper=item["estimated_profit_impact_upper"],
                data_confidence=item["data_confidence"],
                feasibility=item["feasibility"],
                speed=item["speed"],
                risk_penalty=item["risk_penalty"],
                constraint_fit=item["constraint_fit"],
                is_disabled=item["is_disabled"],
                disabled_reason=item["disabled_reason"],
                reason=item["reason"],
                recommended_action=item["recommended_action"],
                recommended_experiment_method=item["recommended_experiment_method"],
                raw=item,
            ))

    @staticmethod
    def _json_value(value: Any) -> Any:
        if pd.isna(value) if not isinstance(value, (list, dict, str)) else False:
            return None
        if hasattr(value, "isoformat"):
            return value.isoformat()
        if hasattr(value, "item"):
            try:
                return value.item()
            except ValueError:
                return str(value)
        if isinstance(value, float):
            return float(value)
        return value
