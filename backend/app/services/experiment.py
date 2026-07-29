from __future__ import annotations

import json
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.schemas import ExperimentCreate, ExperimentUpdate, ManualExperimentResultCreate
from app.services.analysis_engine import AnalysisEngineService
from app.services.io import records_from_dataframe


METRIC_ALIASES = {
    "贡献利润": "contribution_profit",
    "contribution_profit": "contribution_profit",
    "转化率": "visitor_conversion_rate",
    "visitor_conversion_rate": "visitor_conversion_rate",
    "退款损失率": "refund_loss_rate",
    "refund_loss_rate": "refund_loss_rate",
    "推广ROAS": "ad_roas",
    "ad_roas": "ad_roas",
    "单件贡献利润": "unit_contribution_profit",
    "unit_contribution_profit": "unit_contribution_profit",
}

ALLOWED_EXPERIMENT_CONTENT_TYPES = {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"}
SENSITIVE_FIELD_TOKENS = ("手机号", "手机", "电话", "身份证", "收货地址", "详细地址", "address", "phone", "mobile", "id_card", "identity")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_CARD_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")

METRIC_DEFINITIONS = {
    "contribution_profit": {"direction": "higher", "kind": "sum", "minimum_sample": 20},
    "visitor_conversion_rate": {"direction": "higher", "kind": "ratio", "numerator": "paid_buyers", "denominator": "visitors", "minimum_sample": 20},
    "refund_loss_rate": {"direction": "lower", "kind": "ratio", "numerator": "refund_amount", "denominator": "sales_with_subsidy", "minimum_sample": 20},
    "ad_roas": {"direction": "higher", "kind": "ratio", "numerator": "ad_attributed_sales", "denominator": "ad_spend", "minimum_sample": 20},
    "unit_contribution_profit": {"direction": "higher", "kind": "ratio", "numerator": "contribution_profit", "denominator": "units_sold", "minimum_sample": 20},
}


def jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def parse_date(value) -> date | None:
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


class ExperimentService:
    def create(self, db: Session, shop: models.Shop, payload: ExperimentCreate) -> models.Experiment:
        self._validate_payload(db, shop, payload)
        strategy = None
        analysis_run = None
        if payload.strategy_id:
            strategy = db.query(models.StrategyCandidate).filter_by(id=payload.strategy_id, shop_id=shop.id, tenant_id=shop.tenant_id).first()
            if strategy:
                analysis_run = db.query(models.AnalysisRun).filter_by(id=strategy.analysis_run_id, shop_id=shop.id, tenant_id=shop.tenant_id).first()
        experiment = models.Experiment(
            shop_id=shop.id,
            tenant_id=shop.tenant_id,
            merchant_id=shop.merchant_id,
            analysis_run_id=strategy.analysis_run_id if strategy else None,
            upload_batch_id=analysis_run.upload_batch_id if analysis_run else None,
            **payload.model_dump(),
        )
        db.add(experiment)
        db.flush()
        for metric_name, role in ((payload.core_metric, "core"), (payload.guardrail_metric, "guardrail")):
            db.add(models.ExperimentMetric(shop_id=shop.id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, experiment_id=experiment.id, metric_name=metric_name, metric_role=role))
        db.commit()
        db.refresh(experiment)
        return experiment

    def update(self, db: Session, shop: models.Shop, experiment: models.Experiment, payload: ExperimentUpdate) -> models.Experiment:
        values = payload.model_dump(exclude_unset=True)
        candidate = ExperimentCreate(
            diagnosis_id=values.get("diagnosis_id", experiment.diagnosis_id),
            strategy_id=values.get("strategy_id", experiment.strategy_id),
            name=values.get("name", experiment.name),
            hypothesis=values.get("hypothesis", experiment.hypothesis),
            method=values.get("method", experiment.method),
            target_sku=values.get("target_sku", experiment.target_sku),
            control_sku=values.get("control_sku", experiment.control_sku),
            start_date=values.get("start_date", experiment.start_date),
            end_date=values.get("end_date", experiment.end_date),
            core_metric=values.get("core_metric", experiment.core_metric),
            guardrail_metric=values.get("guardrail_metric", experiment.guardrail_metric),
            stop_condition=values.get("stop_condition", experiment.stop_condition),
            notes=values.get("notes", experiment.notes),
        )
        self._validate_payload(db, shop, candidate)
        for key, value in values.items():
            setattr(experiment, key, value)
        db.commit()
        db.refresh(experiment)
        return experiment

    def start(self, db: Session, experiment: models.Experiment) -> models.Experiment:
        experiment.status = "running"
        experiment.progress = 0.05
        db.commit()
        db.refresh(experiment)
        return experiment

    def stop(self, db: Session, experiment: models.Experiment) -> models.Experiment:
        experiment.status = "stopped"
        db.commit()
        db.refresh(experiment)
        return experiment

    def save_manual_result(self, db: Session, experiment: models.Experiment, payload: ManualExperimentResultCreate) -> models.ExperimentResult:
        result = self._decision(
            core_before=payload.baseline_core_metric,
            core_after=payload.treatment_core_metric,
            guard_before=payload.baseline_guardrail_metric,
            guard_after=payload.treatment_guardrail_metric,
            profit_before=payload.baseline_contribution_profit,
            profit_after=payload.treatment_contribution_profit,
            sample_size=payload.baseline_orders + payload.treatment_orders,
            core_metric=METRIC_ALIASES.get(experiment.core_metric, experiment.core_metric),
            guard_metric=METRIC_ALIASES.get(experiment.guardrail_metric, experiment.guardrail_metric),
        )
        metric_values = {**payload.model_dump(), **result}
        record = models.ExperimentResult(
            shop_id=experiment.shop_id,
            tenant_id=experiment.tenant_id,
            merchant_id=experiment.merchant_id,
            experiment_id=experiment.id,
            result_date=str(date.today()),
            metric_values=metric_values,
            conclusion=result["recommendation"],
        )
        experiment.status = "completed" if result["recommendation"] != "inconclusive" else "inconclusive"
        experiment.progress = 1.0
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    def save_experiment_data(self, db: Session, experiment: models.Experiment, filename: str, stream: BinaryIO, phase: str, group: str, content_type: str | None = None) -> int:
        settings = get_settings()
        if Path(filename or "").suffix.lower() != ".csv":
            raise HTTPException(status_code=400, detail="只允许上传CSV文件。")
        if content_type and content_type.split(";")[0].strip().lower() not in ALLOWED_EXPERIMENT_CONTENT_TYPES:
            raise HTTPException(status_code=400, detail="文件类型不被支持，请上传CSV。")
        content = stream.read()
        if len(content) > settings.max_upload_mb * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"单个CSV不能超过{settings.max_upload_mb}MB。")
        frame = pd.read_csv(BytesIO(content), encoding="utf-8-sig", index_col=False)
        if len(frame) > settings.max_upload_rows:
            raise HTTPException(status_code=413, detail=f"单个CSV不能超过{settings.max_upload_rows}行。")
        columns = [str(column) for column in frame.columns]
        if any(any(token.lower() in column.lower() for token in SENSITIVE_FIELD_TOKENS) for column in columns):
            raise HTTPException(status_code=400, detail="演示版拒绝包含手机号、身份证号或详细地址等敏感字段的CSV。")
        sample = frame.head(200).astype(str).to_csv(index=False)
        if PHONE_RE.search(sample) or ID_CARD_RE.search(sample):
            raise HTTPException(status_code=400, detail="演示版拒绝包含明显个人敏感信息的CSV。")
        records = records_from_dataframe(frame)
        count = 0
        for raw in records:
            db.add(models.ExperimentData(
                shop_id=experiment.shop_id,
                tenant_id=experiment.tenant_id,
                merchant_id=experiment.merchant_id,
                experiment_id=experiment.id,
                phase=phase,
                group=group,
                stat_date=parse_date(raw.get("stat_date")),
                sku_code=str(raw.get("sku_code") or ""),
                raw=jsonable({**raw, "_source_filename": filename}),
            ))
            count += 1
        db.commit()
        return count

    def analyze(self, db: Session, experiment: models.Experiment) -> dict:
        records = db.query(models.ExperimentData).filter_by(
            shop_id=experiment.shop_id,
            tenant_id=experiment.tenant_id,
            experiment_id=experiment.id,
        ).all()
        if not records:
            latest = db.query(models.ExperimentResult).filter_by(
                shop_id=experiment.shop_id,
                tenant_id=experiment.tenant_id,
                experiment_id=experiment.id,
            ).order_by(models.ExperimentResult.created_at.desc()).first()
            if latest:
                return self._result_payload(experiment, latest.metric_values)
            return self._empty_result(experiment, "没有实验结果数据。")

        frame = pd.DataFrame([item.raw | {"phase": item.phase, "group": item.group} for item in records])
        if frame.empty:
            return self._empty_result(experiment, "实验数据为空。")
        result = self._analyze_frame(db, experiment, frame)
        db.add(models.ExperimentResult(
            shop_id=experiment.shop_id,
            tenant_id=experiment.tenant_id,
            merchant_id=experiment.merchant_id,
            experiment_id=experiment.id,
            result_date=str(date.today()),
            metric_values=result,
            conclusion=result["recommendation"],
        ))
        experiment.status = "completed" if result["recommendation"] != "inconclusive" else "inconclusive"
        experiment.progress = 1.0
        db.commit()
        return self._result_payload(experiment, result)

    def latest_result(self, db: Session, experiment: models.Experiment) -> dict:
        latest = db.query(models.ExperimentResult).filter_by(
            shop_id=experiment.shop_id,
            tenant_id=experiment.tenant_id,
            experiment_id=experiment.id,
        ).order_by(models.ExperimentResult.created_at.desc()).first()
        if not latest:
            return self._empty_result(experiment, "尚未生成实验复盘。")
        return self._result_payload(experiment, latest.metric_values)

    def _validate_payload(self, db: Session, shop: models.Shop, payload: ExperimentCreate) -> None:
        start = pd.to_datetime(payload.start_date, errors="coerce")
        end = pd.to_datetime(payload.end_date, errors="coerce")
        if pd.isna(start) or pd.isna(end) or start >= end:
            raise HTTPException(status_code=422, detail="实验开始日期必须早于结束日期。")
        if payload.method == "control_sku" and not payload.control_sku:
            raise HTTPException(status_code=422, detail="对照SKU实验必须填写对照SKU。")
        if payload.strategy_id:
            strategy = db.query(models.StrategyCandidate).filter_by(id=payload.strategy_id, shop_id=shop.id, tenant_id=shop.tenant_id).first()
            if not strategy:
                raise HTTPException(status_code=404, detail="策略不存在。")
            if strategy.is_disabled:
                raise HTTPException(status_code=400, detail=strategy.disabled_reason or "该策略受商品约束限制，不能创建实验。")
            if strategy.diagnosis_id and payload.diagnosis_id and strategy.diagnosis_id != payload.diagnosis_id:
                raise HTTPException(status_code=422, detail="策略与诊断不属于同一问题。")
        if payload.diagnosis_id:
            diagnosis = db.query(models.Diagnosis).filter_by(id=payload.diagnosis_id, shop_id=shop.id, tenant_id=shop.tenant_id).first()
            if not diagnosis:
                raise HTTPException(status_code=404, detail="诊断不存在。")
        self._require_sku(db, shop, payload.target_sku)
        if payload.control_sku:
            self._require_sku(db, shop, payload.control_sku)

    def _require_sku(self, db: Session, shop: models.Shop, sku_code: str) -> None:
        exists = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id, sku_code=sku_code).first()
        if not exists:
            raise HTTPException(status_code=404, detail="SKU不存在。")

    def _analyze_frame(self, db: Session, experiment: models.Experiment, frame: pd.DataFrame) -> dict:
        metric = METRIC_ALIASES.get(experiment.core_metric, experiment.core_metric)
        guard = METRIC_ALIASES.get(experiment.guardrail_metric, experiment.guardrail_metric)
        frame = self._prepare_experiment_metrics(db, experiment, frame)
        profit_block = self._profit_metric_block(frame, experiment, metric, guard)
        if profit_block:
            return profit_block
        if experiment.method == "control_sku":
            target = self._phase_values(frame[(frame["group"] == "target") | (frame["sku_code"].astype(str) == experiment.target_sku)], metric, guard)
            control = self._phase_values(frame[(frame["group"] == "control") | (frame["sku_code"].astype(str) == str(experiment.control_sku))], metric, guard)
            base = self._decision(*target[:6], sample_size=target[6], core_metric=metric, guard_metric=guard)
            target_effect = self._safe_change(target[1], target[0])
            control_effect = self._safe_change(control[1], control[0])
            target_guard_effect = self._safe_change(target[3], target[2])
            control_guard_effect = self._safe_change(control[3], control[2])
            base["net_effect"] = target_effect - control_effect if target_effect is not None and control_effect is not None else None
            net_guard = target_guard_effect - control_guard_effect if target_guard_effect is not None and control_guard_effect is not None else None
            base.update(self._recommendation(base["net_effect"], net_guard, target[6], metric, guard))
            base["uncertainty"] = "对照SKU实验属于准实验，不等同随机A/B测试；净效果为实验SKU变化减去对照SKU同期变化。"
            return base
        values = self._phase_values(frame, metric, guard)
        return self._decision(*values[:6], sample_size=values[6], core_metric=metric, guard_metric=guard)

    def _phase_values(self, frame: pd.DataFrame, metric: str, guard: str) -> tuple[float, float, float, float, float, float, int]:
        baseline = frame[frame["phase"] == "baseline"]
        treatment = frame[frame["phase"] == "treatment"]
        return (
            self._metric_value(baseline, metric),
            self._metric_value(treatment, metric),
            self._metric_value(baseline, guard),
            self._metric_value(treatment, guard),
            float(baseline["contribution_profit"].sum(skipna=True)) if "contribution_profit" in frame.columns else 0.0,
            float(treatment["contribution_profit"].sum(skipna=True)) if "contribution_profit" in frame.columns else 0.0,
            int(pd.to_numeric(frame.get("order_count", 0), errors="coerce").fillna(0).sum()),
        )

    def _decision(self, core_before: float, core_after: float, guard_before: float, guard_after: float, profit_before: float, profit_after: float = 0.0, sample_size: int = 0, core_metric: str = "contribution_profit", guard_metric: str = "refund_loss_rate") -> dict:
        core_change = core_after - core_before
        core_rate = self._safe_change(core_after, core_before)
        guard_change = guard_after - guard_before
        guard_rate = self._safe_change(guard_after, guard_before)
        profit_change = profit_after - profit_before
        decision = self._recommendation(core_change, guard_change, sample_size, core_metric, guard_metric)
        recommendation = decision["recommendation"]
        sufficiency = decision["data_sufficiency"]
        return {
            "core_metric_change": core_change,
            "core_metric_change_rate": core_rate,
            "guardrail_metric_change": guard_change,
            "guardrail_metric_change_rate": guard_rate,
            "contribution_profit_change": profit_change,
            "net_effect": core_rate,
            "sample_size": sample_size,
            "data_sufficiency": sufficiency,
            "recommendation": recommendation,
            "uncertainty": "该复盘基于V0.1规则计算，未进行随机分流和统计显著性检验。",
            "next_step": {"expand": "扩大到更多SKU或更长周期。", "adjust": "保留有效动作并修正护栏风险。", "stop": "停止该策略并复盘原因。", "continue": "延长观察周期。", "inconclusive": "补充样本后重新判断。"}[recommendation],
        }

    def _recommendation(self, core_delta: float | None, guard_delta: float | None, sample_size: int, core_metric: str, guard_metric: str) -> dict:
        minimum_sample = max(METRIC_DEFINITIONS.get(core_metric, {}).get("minimum_sample", 20), METRIC_DEFINITIONS.get(guard_metric, {}).get("minimum_sample", 20))
        if sample_size < minimum_sample or core_delta is None:
            return {"recommendation": "inconclusive", "data_sufficiency": "insufficient"}
        core_improved = self._is_improved(core_delta, core_metric)
        core_worse = self._is_worse(core_delta, core_metric)
        guard_worse = self._is_worse(guard_delta or 0.0, guard_metric)
        if core_improved and not guard_worse:
            return {"recommendation": "expand", "data_sufficiency": "sufficient"}
        if core_improved and guard_worse:
            return {"recommendation": "adjust", "data_sufficiency": "sufficient"}
        if core_worse:
            return {"recommendation": "stop", "data_sufficiency": "sufficient"}
        return {"recommendation": "continue", "data_sufficiency": "partial"}

    def _result_payload(self, experiment: models.Experiment, values: dict) -> dict:
        return {
            "experiment_id": experiment.id,
            "status": experiment.status,
            "method": experiment.method,
            "sample_size": int(values.get("sample_size", 0) or (values.get("baseline_orders", 0) or 0) + (values.get("treatment_orders", 0) or 0) or 0),
            **{key: values.get(key) for key in ("core_metric_change", "core_metric_change_rate", "guardrail_metric_change", "guardrail_metric_change_rate", "contribution_profit_change", "net_effect", "data_sufficiency", "recommendation", "uncertainty", "next_step")},
        }

    def _empty_result(self, experiment: models.Experiment, uncertainty: str) -> dict:
        return {
            "experiment_id": experiment.id,
            "status": experiment.status,
            "method": experiment.method,
            "sample_size": 0,
            "data_sufficiency": "insufficient",
            "recommendation": "inconclusive",
            "uncertainty": uncertainty,
            "next_step": "补充实验数据或手工录入结果。",
        }

    def _ensure_metrics(self, frame: pd.DataFrame) -> None:
        for column in ["paid_amount", "platform_subsidy_amount", "refund_amount", "units_sold", "ad_spend", "ad_attributed_sales", "paid_buyers", "visitors", "order_count"]:
            if column not in frame.columns:
                frame[column] = 0
            frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0)
        if "contribution_profit" not in frame.columns:
            frame["contribution_profit"] = pd.NA
        else:
            frame["contribution_profit"] = pd.to_numeric(frame["contribution_profit"], errors="coerce")
        if "profit_status" not in frame.columns:
            frame["profit_status"] = "cost_missing"
        frame["visitor_conversion_rate"] = frame["paid_buyers"] / frame["visitors"].replace(0, pd.NA)
        frame["refund_loss_rate"] = frame["refund_amount"] / (frame["paid_amount"] + frame["platform_subsidy_amount"]).replace(0, pd.NA)
        frame["ad_roas"] = frame["ad_attributed_sales"] / frame["ad_spend"].replace(0, pd.NA)
        frame["unit_contribution_profit"] = frame["contribution_profit"] / frame["units_sold"].replace(0, pd.NA)
        for column in ["visitor_conversion_rate", "refund_loss_rate", "ad_roas"]:
            frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0)

    def _metric_value(self, frame: pd.DataFrame, metric: str) -> float:
        if frame.empty or metric not in frame.columns:
            return 0.0
        definition = METRIC_DEFINITIONS.get(metric, {"kind": "sum"})
        if definition["kind"] == "sum":
            return float(pd.to_numeric(frame[metric], errors="coerce").fillna(0).sum())
        numerator = str(definition["numerator"])
        denominator = str(definition["denominator"])
        denominator_series = frame["paid_amount"] + frame["platform_subsidy_amount"] if denominator == "sales_with_subsidy" else frame.get(denominator, 0)
        denom = float(pd.to_numeric(denominator_series, errors="coerce").fillna(0).sum())
        if denom == 0:
            return 0.0
        return float(pd.to_numeric(frame.get(numerator, 0), errors="coerce").fillna(0).sum() / denom)

    def _prepare_experiment_metrics(self, db: Session, experiment: models.Experiment, frame: pd.DataFrame) -> pd.DataFrame:
        cost_query = db.query(models.SkuCost).filter_by(shop_id=experiment.shop_id, tenant_id=experiment.tenant_id)
        upload_batch_id = experiment.upload_batch_id
        if not upload_batch_id and experiment.analysis_run_id:
            run = db.query(models.AnalysisRun).filter_by(id=experiment.analysis_run_id, shop_id=experiment.shop_id, tenant_id=experiment.tenant_id).first()
            upload_batch_id = run.upload_batch_id if run else None
        if upload_batch_id:
            cost_query = cost_query.filter_by(upload_batch_id=upload_batch_id)
        costs = pd.DataFrame([row.raw for row in cost_query.all()])
        calculated = AnalysisEngineService()._calculate_daily_metrics(frame.copy(), costs) if not costs.empty else frame.copy()
        if "phase" not in calculated.columns:
            calculated["phase"] = frame["phase"].values
        if "group" not in calculated.columns:
            calculated["group"] = frame["group"].values
        self._ensure_metrics(calculated)
        return calculated

    def _profit_metric_block(self, frame: pd.DataFrame, experiment: models.Experiment, metric: str, guard: str) -> dict | None:
        if not ({metric, guard} & {"contribution_profit", "unit_contribution_profit"}):
            return None
        target = frame[(frame["group"] == "target") | (frame["sku_code"].astype(str) == experiment.target_sku)]
        sample_size = int(pd.to_numeric(target.get("order_count", 0), errors="coerce").fillna(0).sum()) if not target.empty else 0
        missing_cost = target.empty or "contribution_profit" not in target.columns or target["contribution_profit"].isna().any() or target.get("profit_status", pd.Series(dtype=str)).astype(str).eq("cost_missing").any()
        if not missing_cost:
            return None
        return {
            "core_metric_change": None,
            "core_metric_change_rate": None,
            "guardrail_metric_change": None,
            "guardrail_metric_change_rate": None,
            "contribution_profit_change": None,
            "net_effect": None,
            "sample_size": sample_size,
            "data_sufficiency": "insufficient",
            "recommendation": "inconclusive",
            "uncertainty": "缺少有效成本，无法计算利润实验结果。",
            "next_step": "补充该批次有效成本后重新分析实验。",
        }

    @staticmethod
    def _is_improved(delta: float, metric: str) -> bool:
        return delta > 0 if METRIC_DEFINITIONS.get(metric, {}).get("direction") != "lower" else delta < 0

    @staticmethod
    def _is_worse(delta: float, metric: str) -> bool:
        return delta < 0 if METRIC_DEFINITIONS.get(metric, {}).get("direction") != "lower" else delta > 0

    @staticmethod
    def _safe_change(after: float, before: float) -> float | None:
        if before == 0:
            return None
        return (after - before) / abs(before)
