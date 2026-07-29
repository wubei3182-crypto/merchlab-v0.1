from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.database import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, onupdate=now_utc)


class TenantMixin:
    tenant_id: Mapped[str] = mapped_column(String(64), default="local-dev", index=True)
    merchant_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class Shop(Base, TimestampMixin, TenantMixin):
    __tablename__ = "shops"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    platform: Mapped[str] = mapped_column(String(40), default="pinduoduo")
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    is_temporary: Mapped[bool] = mapped_column(Boolean, default=False)
    demo_session_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(40), default="created")

    uploads: Mapped[list["DataUpload"]] = relationship(back_populates="shop", cascade="all, delete-orphan")


class ShopScopedMixin(TimestampMixin, TenantMixin):
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    shop_id: Mapped[str] = mapped_column(String(36), ForeignKey("shops.id", ondelete="CASCADE"), index=True)


class DataUpload(Base, ShopScopedMixin):
    __tablename__ = "data_uploads"

    upload_batch_id: Mapped[str] = mapped_column(String(36), index=True)
    file_type: Mapped[str] = mapped_column(String(40))
    filename: Mapped[str] = mapped_column(String(240))
    storage_path: Mapped[str] = mapped_column(Text)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="uploaded")
    validation_result: Mapped[dict] = mapped_column(JSON, default=dict)

    shop: Mapped[Shop] = relationship(back_populates="uploads")


class AnalysisRun(Base, ShopScopedMixin):
    __tablename__ = "analysis_runs"

    upload_batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_step: Mapped[str | None] = mapped_column(String(120), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[dict] = mapped_column(JSON, default=dict)


class SkuDailyMetric(Base, ShopScopedMixin):
    __tablename__ = "sku_daily_metrics"

    upload_batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    stat_date: Mapped[datetime | None] = mapped_column(Date, nullable=True, index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class SkuCost(Base, ShopScopedMixin):
    __tablename__ = "sku_costs"

    upload_batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    effective_date: Mapped[datetime | None] = mapped_column(Date, nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class RefundEvent(Base, ShopScopedMixin):
    __tablename__ = "refund_events"

    upload_batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_date: Mapped[datetime | None] = mapped_column(Date, nullable=True, index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    event_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class SkuAnalysisResult(Base, ShopScopedMixin):
    __tablename__ = "sku_analysis_results"

    analysis_run_id: Mapped[str] = mapped_column(String(36), index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    sku_name: Mapped[str] = mapped_column(String(240))
    net_sales_revenue: Mapped[float] = mapped_column(Float, default=0)
    gross_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_gross_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_profit_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_profit_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_margin: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_margin_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    contribution_margin_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit_contribution_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    ad_roas: Mapped[float] = mapped_column(Float, default=0)
    refund_loss_rate: Mapped[float] = mapped_column(Float, default=0)
    inventory_days: Mapped[float] = mapped_column(Float, default=0)
    sku_segment: Mapped[str] = mapped_column(String(80), default="未分层")
    risk_type: Mapped[str] = mapped_column(String(120), default="无明显风险")
    cost_confidence: Mapped[str] = mapped_column(String(40), default="high")
    profit_status: Mapped[str] = mapped_column(String(40), default="calculated")
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class Diagnosis(Base, ShopScopedMixin):
    __tablename__ = "diagnoses"

    analysis_run_id: Mapped[str] = mapped_column(String(36), index=True)
    rule_id: Mapped[str] = mapped_column(String(40), index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    title: Mapped[str] = mapped_column(String(240))
    severity: Mapped[str] = mapped_column(String(40))
    analysis_window: Mapped[str] = mapped_column(String(120))
    observation: Mapped[str] = mapped_column(Text)
    impact: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    possible_causes: Mapped[list] = mapped_column(JSON, default=list)
    uncertainty: Mapped[str] = mapped_column(Text, default="")
    recommended_actions: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=0)
    experiment_template: Mapped[dict] = mapped_column(JSON, default=dict)


class StrategyCandidate(Base, ShopScopedMixin):
    __tablename__ = "strategy_candidates"

    analysis_run_id: Mapped[str] = mapped_column(String(36), index=True)
    diagnosis_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    strategy_code: Mapped[str] = mapped_column(String(80), default="", index=True)
    action_type: Mapped[str] = mapped_column(String(80), default="operation")
    issue_type: Mapped[str] = mapped_column(String(160))
    strategy_name: Mapped[str] = mapped_column(String(240))
    priority_score: Mapped[float] = mapped_column(Float, default=0)
    expected_impact: Mapped[float] = mapped_column(Float, default=0)
    estimated_profit_impact_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_profit_impact_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    data_confidence: Mapped[float] = mapped_column(Float, default=0)
    feasibility: Mapped[float] = mapped_column(Float, default=0)
    speed: Mapped[float] = mapped_column(Float, default=0)
    risk_penalty: Mapped[float] = mapped_column(Float, default=0)
    constraint_fit: Mapped[float] = mapped_column(Float, default=0)
    is_disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    disabled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    recommended_action: Mapped[str] = mapped_column(Text)
    recommended_experiment_method: Mapped[str] = mapped_column(String(80), default="before_after")
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class Experiment(Base, ShopScopedMixin):
    __tablename__ = "experiments"

    diagnosis_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    strategy_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    analysis_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    upload_batch_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    hypothesis: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String(80), default="before_after")
    target_sku: Mapped[str] = mapped_column(String(120))
    control_sku: Mapped[str | None] = mapped_column(String(120), nullable=True)
    start_date: Mapped[str] = mapped_column(String(20))
    end_date: Mapped[str] = mapped_column(String(20))
    core_metric: Mapped[str] = mapped_column(String(120))
    guardrail_metric: Mapped[str] = mapped_column(String(120))
    stop_condition: Mapped[str] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    progress: Mapped[float] = mapped_column(Float, default=0)


class ExperimentMetric(Base, ShopScopedMixin):
    __tablename__ = "experiment_metrics"

    experiment_id: Mapped[str] = mapped_column(String(36), index=True)
    metric_name: Mapped[str] = mapped_column(String(120))
    metric_role: Mapped[str] = mapped_column(String(40))
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    target_value: Mapped[float | None] = mapped_column(Float, nullable=True)


class ExperimentResult(Base, ShopScopedMixin):
    __tablename__ = "experiment_results"

    experiment_id: Mapped[str] = mapped_column(String(36), index=True)
    result_date: Mapped[str] = mapped_column(String(20))
    metric_values: Mapped[dict] = mapped_column(JSON, default=dict)
    conclusion: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExperimentData(Base, ShopScopedMixin):
    __tablename__ = "experiment_data"

    experiment_id: Mapped[str] = mapped_column(String(36), index=True)
    phase: Mapped[str] = mapped_column(String(40), default="treatment")
    group: Mapped[str] = mapped_column(String(40), default="target")
    stat_date: Mapped[datetime | None] = mapped_column(Date, nullable=True, index=True)
    sku_code: Mapped[str] = mapped_column(String(120), index=True)
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class AnalyticsEvent(Base, TimestampMixin, TenantMixin):
    __tablename__ = "analytics_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    shop_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    event_name: Mapped[str] = mapped_column(String(120), index=True)
    anonymous_session_id: Mapped[str] = mapped_column(String(120), index=True)
    sku_code: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    strategy_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    experiment_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
