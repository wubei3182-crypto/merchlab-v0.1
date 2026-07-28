from __future__ import annotations

import json
from datetime import date
from typing import BinaryIO

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models
from app.schemas import ExperimentCreate, ExperimentUpdate, ManualExperimentResultCreate
from app.services.io import read_csv_flexible, records_from_dataframe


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
        experiment = models.Experiment(shop_id=shop.id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, **payload.model_dump())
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

    def save_experiment_data(self, db: Session, experiment: models.Experiment, filename: str, stream: BinaryIO, phase: str, group: str) -> int:
        frame = pd.read_csv(stream, encoding="utf-8-sig", index_col=False)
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
        result = self._analyze_frame(experiment, frame)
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

    def _analyze_frame(self, experiment: models.Experiment, frame: pd.DataFrame) -> dict:
        metric = METRIC_ALIASES.get(experiment.core_metric, experiment.core_metric)
        guard = METRIC_ALIASES.get(experiment.guardrail_metric, experiment.guardrail_metric)
        self._ensure_metrics(frame)
        if experiment.method == "control_sku":
            target = self._phase_values(frame[(frame["group"] == "target") | (frame["sku_code"].astype(str) == experiment.target_sku)], metric, guard)
            control = self._phase_values(frame[(frame["group"] == "control") | (frame["sku_code"].astype(str) == str(experiment.control_sku))], metric, guard)
            base = self._decision(*target[:5], sample_size=target[5])
            control_effect = self._safe_change(control[1], control[0])
            base["net_effect"] = base["core_metric_change_rate"] - control_effect if base["core_metric_change_rate"] is not None else None
            base["uncertainty"] = "对照SKU实验属于准实验，不等同随机A/B测试；净效果为实验SKU变化减去对照SKU同期变化。"
            return base
        values = self._phase_values(frame, metric, guard)
        return self._decision(*values[:5], sample_size=values[5])

    def _phase_values(self, frame: pd.DataFrame, metric: str, guard: str) -> tuple[float, float, float, float, float, int]:
        baseline = frame[frame["phase"] == "baseline"]
        treatment = frame[frame["phase"] == "treatment"]
        return (
            self._metric_value(baseline, metric),
            self._metric_value(treatment, metric),
            self._metric_value(baseline, guard),
            self._metric_value(treatment, guard),
            float(treatment["contribution_profit"].sum() - baseline["contribution_profit"].sum()) if "contribution_profit" in frame.columns else 0.0,
            int(pd.to_numeric(frame.get("order_count", 0), errors="coerce").fillna(0).sum()),
        )

    def _decision(self, core_before: float, core_after: float, guard_before: float, guard_after: float, profit_before: float, profit_after: float = 0.0, sample_size: int = 0) -> dict:
        core_change = core_after - core_before
        core_rate = self._safe_change(core_after, core_before)
        guard_change = guard_after - guard_before
        guard_rate = self._safe_change(guard_after, guard_before)
        profit_change = profit_after - profit_before if profit_after else profit_before
        if sample_size < 20:
            recommendation = "inconclusive"
            sufficiency = "insufficient"
        elif core_change > 0 and guard_change <= 0:
            recommendation = "expand"
            sufficiency = "sufficient"
        elif core_change > 0 and guard_change > 0:
            recommendation = "adjust"
            sufficiency = "sufficient"
        elif core_change < 0:
            recommendation = "stop"
            sufficiency = "sufficient"
        else:
            recommendation = "continue"
            sufficiency = "partial"
        return {
            "core_metric_change": core_change,
            "core_metric_change_rate": core_rate,
            "guardrail_metric_change": guard_change,
            "guardrail_metric_change_rate": guard_rate,
            "contribution_profit_change": profit_change,
            "net_effect": core_rate,
            "data_sufficiency": sufficiency,
            "recommendation": recommendation,
            "uncertainty": "该复盘基于V0.1规则计算，未进行随机分流和统计显著性检验。",
            "next_step": {"expand": "扩大到更多SKU或更长周期。", "adjust": "保留有效动作并修正护栏风险。", "stop": "停止该策略并复盘原因。", "continue": "延长观察周期。", "inconclusive": "补充样本后重新判断。"}[recommendation],
        }

    def _result_payload(self, experiment: models.Experiment, values: dict) -> dict:
        return {
            "experiment_id": experiment.id,
            "status": experiment.status,
            "method": experiment.method,
            "sample_size": int(values.get("baseline_orders", 0) or values.get("treatment_orders", 0) or values.get("sample_size", 0) or 0),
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
        for column in ["paid_amount", "platform_subsidy_amount", "refund_amount", "units_sold", "ad_spend", "ad_attributed_sales", "paid_buyers", "visitors", "order_count", "contribution_profit"]:
            if column not in frame.columns:
                frame[column] = 0
            frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0)
        frame["visitor_conversion_rate"] = frame["paid_buyers"] / frame["visitors"].replace(0, pd.NA)
        frame["refund_loss_rate"] = frame["refund_amount"] / frame["paid_amount"].replace(0, pd.NA)
        frame["ad_roas"] = frame["ad_attributed_sales"] / frame["ad_spend"].replace(0, pd.NA)
        frame["unit_contribution_profit"] = frame["contribution_profit"] / frame["units_sold"].replace(0, pd.NA)
        frame.fillna(0, inplace=True)

    def _metric_value(self, frame: pd.DataFrame, metric: str) -> float:
        if frame.empty or metric not in frame.columns:
            return 0.0
        if metric in {"contribution_profit", "order_count"}:
            return float(pd.to_numeric(frame[metric], errors="coerce").fillna(0).sum())
        return float(pd.to_numeric(frame[metric], errors="coerce").fillna(0).mean())

    @staticmethod
    def _safe_change(after: float, before: float) -> float | None:
        if before == 0:
            return None
        return (after - before) / abs(before)
