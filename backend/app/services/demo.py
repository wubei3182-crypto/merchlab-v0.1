from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.schemas import ExperimentCreate
from app.services.analytics import AnalyticsService
from app.services.analysis_engine import AnalysisEngineService
from app.services.data_upload import DataUploadService
from app.services.experiment import ExperimentService


logger = logging.getLogger(__name__)


class DemoService:
    def __init__(self) -> None:
        self.settings = get_settings()

    def get_or_create_demo_shop(self, db: Session, tenant_id: str, session_id: str) -> models.Shop:
        try:
            self.cleanup_expired_demo_data(db)
        except Exception:
            logger.warning("Failed to cleanup expired demo data before demo entry", exc_info=True)
            db.rollback()

        existing = (
            db.query(models.Shop)
            .filter_by(tenant_id=tenant_id, demo_session_id=session_id, is_demo=True)
            .order_by(models.Shop.created_at.desc())
            .first()
        )
        if existing and existing.status == "analyzed":
            AnalyticsService().record(
                db,
                event_name="demo_entered",
                anonymous_session_id=session_id,
                tenant_id=tenant_id,
                shop_id=existing.id,
                metadata={"mode": "reused"},
            )
            return existing

        self._enforce_demo_shop_limit(db, tenant_id, session_id)
        now = datetime.now(timezone.utc)
        shop = models.Shop(
            tenant_id=tenant_id,
            demo_session_id=session_id,
            name="演示店铺｜拼多多纸品分销商",
            platform="pinduoduo",
            category="家清纸品",
            is_demo=True,
            is_temporary=True,
            expires_at=now + timedelta(hours=self.settings.demo_data_retention_hours),
            status="created",
        )
        db.add(shop)
        db.commit()
        db.refresh(shop)

        upload_id, _validation = DataUploadService().create_demo_upload(db, shop)
        run = models.AnalysisRun(shop_id=shop.id, tenant_id=tenant_id, upload_batch_id=upload_id, status="pending")
        db.add(run)
        db.commit()
        AnalysisEngineService().run(db, shop, run)
        db.refresh(shop)
        self._create_demo_experiments(db, shop)
        AnalyticsService().record(
            db,
            event_name="demo_entered",
            anonymous_session_id=session_id,
            tenant_id=tenant_id,
            shop_id=shop.id,
            metadata={"mode": "created"},
        )
        return shop

    def reset_demo_shop(self, db: Session, tenant_id: str, session_id: str) -> dict[str, int | str]:
        shops = db.query(models.Shop).filter_by(tenant_id=tenant_id, demo_session_id=session_id, is_demo=True).all()
        deleted_records = 0
        deleted_files = 0
        uploader = DataUploadService()
        for shop in shops:
            result = uploader.delete_shop_data(db, shop, delete_shop=True)
            deleted_records += int(result["deleted_records"])
            deleted_files += int(result["deleted_files"])
        return {"status": "reset", "deleted_records": deleted_records, "deleted_files": deleted_files}

    def cleanup_expired_demo_data(self, db: Session) -> dict[str, int]:
        cutoff = datetime.now(timezone.utc)
        shops = (
            db.query(models.Shop)
            .filter(models.Shop.is_temporary.is_(True), models.Shop.expires_at.isnot(None), models.Shop.expires_at <= cutoff)
            .all()
        )
        deleted_records = 0
        deleted_files = 0
        uploader = DataUploadService()
        for shop in shops:
            result = uploader.delete_shop_data(db, shop, delete_shop=True)
            deleted_records += int(result["deleted_records"])
            deleted_files += int(result["deleted_files"])
        return {"deleted_shops": len(shops), "deleted_records": deleted_records, "deleted_files": deleted_files}

    def _enforce_demo_shop_limit(self, db: Session, tenant_id: str, session_id: str) -> None:
        count = db.query(models.Shop).filter_by(tenant_id=tenant_id, demo_session_id=session_id, is_demo=True).count()
        if count >= self.settings.max_demo_shops_per_session:
            oldest = (
                db.query(models.Shop)
                .filter_by(tenant_id=tenant_id, demo_session_id=session_id, is_demo=True)
                .order_by(models.Shop.created_at.asc())
                .first()
            )
            if oldest:
                DataUploadService().delete_shop_data(db, oldest, delete_shop=True)

    def _create_demo_experiments(self, db: Session, shop: models.Shop) -> None:
        strategies = db.query(models.StrategyCandidate).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id).all()
        r003_strategy = self._pick_strategy(strategies, rule_id="R003", fallback_sku="PAPER-T003")
        r009_strategy = self._pick_strategy(strategies, rule_id="R009", fallback_sku="PAPER-T010")
        service = ExperimentService()
        if r003_strategy:
            experiment = service.create(
                db,
                shop,
                ExperimentCreate(
                    strategy_id=r003_strategy.id,
                    diagnosis_id=r003_strategy.diagnosis_id,
                    name="演示实验｜推广预算转移复盘",
                    hypothesis="演示数据：暂停低效投放并将预算转移到高利润SKU后，贡献利润改善且退款率不恶化。",
                    method="before_after",
                    target_sku=r003_strategy.sku_code,
                    start_date="2026-07-01",
                    end_date="2026-07-14",
                    core_metric="贡献利润",
                    guardrail_metric="退款损失率",
                    stop_condition="贡献利润连续3天低于基线或退款损失率上升超过2个百分点。",
                    notes="演示数据，非真实商家案例。",
                ),
            )
            self._store_result(
                db,
                experiment,
                {
                    "sample_size": 132,
                    "core_metric_change": 1860,
                    "core_metric_change_rate": 0.31,
                    "guardrail_metric_change": -0.004,
                    "guardrail_metric_change_rate": -0.08,
                    "contribution_profit_change": 1860,
                    "net_effect": 0.31,
                    "data_sufficiency": "sufficient",
                    "recommendation": "expand",
                    "uncertainty": "演示数据：基于前后对比，未进行随机分流和统计显著性检验。",
                    "next_step": "扩大到更多高利润SKU，并继续监控退款损失率。",
                },
            )
        if r009_strategy:
            experiment = service.create(
                db,
                shop,
                ExperimentCreate(
                    strategy_id=r009_strategy.id,
                    diagnosis_id=r009_strategy.diagnosis_id,
                    name="演示实验｜限价SKU主图与规格教育复盘",
                    hypothesis="演示数据：不继续降价，改用主图和规格教育提升转化率。",
                    method="control_sku",
                    target_sku=r009_strategy.sku_code,
                    control_sku="PAPER-T001",
                    start_date="2026-07-01",
                    end_date="2026-07-14",
                    core_metric="转化率",
                    guardrail_metric="退款损失率",
                    stop_condition="转化率低于对照SKU净效果或退款损失率上升超过2个百分点。",
                    notes="演示数据，非真实商家案例；对照SKU实验属于准实验。",
                ),
            )
            self._store_result(
                db,
                experiment,
                {
                    "sample_size": 38,
                    "core_metric_change": 0.018,
                    "core_metric_change_rate": 0.12,
                    "guardrail_metric_change": 0.001,
                    "guardrail_metric_change_rate": 0.03,
                    "contribution_profit_change": 420,
                    "net_effect": 0.041,
                    "data_sufficiency": "partial",
                    "recommendation": "continue",
                    "uncertainty": "演示数据：实验SKU转化率改善，但样本有限；对照SKU实验属于准实验，不等同随机A/B测试。",
                    "next_step": "继续观察一周，补充样本后再决定是否扩大。",
                },
            )

    def _pick_strategy(self, strategies: list[models.StrategyCandidate], rule_id: str, fallback_sku: str) -> models.StrategyCandidate | None:
        for strategy in strategies:
            if strategy.is_disabled:
                continue
            if strategy.strategy_code.startswith(rule_id):
                return strategy
        for strategy in strategies:
            if not strategy.is_disabled and strategy.sku_code == fallback_sku:
                return strategy
        return None

    def _store_result(self, db: Session, experiment: models.Experiment, values: dict) -> None:
        db.add(
            models.ExperimentResult(
                shop_id=experiment.shop_id,
                tenant_id=experiment.tenant_id,
                experiment_id=experiment.id,
                result_date=str(date.today()),
                metric_values=values,
                conclusion=str(values["recommendation"]),
            )
        )
        experiment.status = "completed" if values["recommendation"] != "inconclusive" else "inconclusive"
        experiment.progress = 1.0
        db.commit()
