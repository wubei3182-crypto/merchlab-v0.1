from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ShopCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    platform: str = "pinduoduo"
    category: str | None = None
    merchant_id: str | None = None
    use_demo_data: bool = False


class ShopRead(BaseModel):
    id: str
    name: str
    platform: str
    category: str | None
    is_demo: bool
    is_temporary: bool = False
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ValidationIssue(BaseModel):
    level: str
    file_type: str
    field: str | None = None
    message: str
    rows: list[int] = Field(default_factory=list)


class FileValidationSummary(BaseModel):
    file_type: str
    filename: str
    row_count: int
    date_range: tuple[str | None, str | None] = (None, None)
    sku_count: int
    required_fields_ok: bool
    missing_fields: list[str] = Field(default_factory=list)
    duplicate_count: int = 0
    unknown_skus: list[str] = Field(default_factory=list)
    issues: list[ValidationIssue] = Field(default_factory=list)


class UploadValidationRead(BaseModel):
    upload_id: str
    shop_id: str
    can_start_analysis: bool
    completeness_level: str = "L3"
    available_features: list[str] = Field(default_factory=list)
    unavailable_features: list[str] = Field(default_factory=list)
    missing_for_next_level: list[str] = Field(default_factory=list)
    files: list[FileValidationSummary]
    blocking_errors: list[ValidationIssue]
    warnings: list[ValidationIssue]


class UploadRead(BaseModel):
    upload_id: str
    shop_id: str
    status: str
    validation: UploadValidationRead


class AnalysisRunRead(BaseModel):
    id: str
    shop_id: str
    upload_batch_id: str | None = None
    status: str
    error_step: str | None = None
    error_message: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"from_attributes": True}


class AnalysisRunCreate(BaseModel):
    upload_batch_id: str


class DashboardRead(BaseModel):
    shop_id: str
    analysis_id: str
    upload_batch_id: str | None = None
    is_demo: bool
    completeness_level: str = "L3"
    profit_metric_mode: str = "contribution_profit"
    period: dict[str, str | None]
    kpis: dict[str, Any]
    trend: list[dict[str, Any]]
    high_priority_issues: list[dict[str, Any]]
    recommended_actions: list[dict[str, Any]]


class SkuRead(BaseModel):
    id: str
    sku_code: str
    sku_name: str
    net_sales_revenue: float
    gross_profit: float | None = None
    gross_margin: float | None = None
    unit_gross_profit: float | None = None
    contribution_profit: float | None = None
    contribution_profit_lower: float | None = None
    contribution_profit_upper: float | None = None
    contribution_margin: float | None = None
    contribution_margin_lower: float | None = None
    contribution_margin_upper: float | None = None
    unit_contribution_profit: float | None = None
    ad_roas: float
    refund_loss_rate: float
    inventory_days: float
    sku_segment: str
    risk_type: str
    cost_confidence: str = "high"
    profit_status: str = "calculated"
    raw: dict[str, Any]

    model_config = {"from_attributes": True}


class DiagnosisRead(BaseModel):
    id: str
    rule_id: str
    sku_code: str
    title: str
    severity: str
    analysis_window: str
    observation: str
    impact: str
    evidence: list[Any]
    possible_causes: list[Any]
    uncertainty: str
    recommended_actions: list[Any]
    confidence: float
    experiment_template: dict[str, Any]

    model_config = {"from_attributes": True}


class StrategyRead(BaseModel):
    id: str
    diagnosis_id: str | None
    sku_code: str
    strategy_code: str
    action_type: str
    issue_type: str
    strategy_name: str
    priority_score: float
    expected_impact: float
    estimated_profit_impact_lower: float | None = None
    estimated_profit_impact_upper: float | None = None
    data_confidence: float
    feasibility: float
    speed: float
    risk_penalty: float
    constraint_fit: float
    is_disabled: bool
    disabled_reason: str | None
    reason: str
    recommended_action: str
    recommended_experiment_method: str
    raw: dict[str, Any]

    model_config = {"from_attributes": True}


class ExperimentCreate(BaseModel):
    diagnosis_id: str | None = None
    strategy_id: str | None = None
    name: str
    hypothesis: str
    method: str = "before_after"
    target_sku: str
    control_sku: str | None = None
    start_date: str
    end_date: str
    core_metric: str
    guardrail_metric: str
    stop_condition: str
    notes: str | None = None


class ExperimentUpdate(BaseModel):
    name: str | None = None
    hypothesis: str | None = None
    method: str | None = None
    target_sku: str | None = None
    control_sku: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    core_metric: str | None = None
    guardrail_metric: str | None = None
    stop_condition: str | None = None
    notes: str | None = None
    status: str | None = None


class ManualExperimentResultCreate(BaseModel):
    baseline_core_metric: float
    treatment_core_metric: float
    baseline_guardrail_metric: float
    treatment_guardrail_metric: float
    baseline_orders: int
    treatment_orders: int
    baseline_contribution_profit: float
    treatment_contribution_profit: float
    notes: str | None = None


class ExperimentResultRead(BaseModel):
    experiment_id: str
    status: str
    method: str
    sample_size: int
    core_metric_change: float | None = None
    core_metric_change_rate: float | None = None
    guardrail_metric_change: float | None = None
    guardrail_metric_change_rate: float | None = None
    contribution_profit_change: float | None = None
    net_effect: float | None = None
    data_sufficiency: str
    recommendation: str
    uncertainty: str
    next_step: str


class ExperimentRead(ExperimentCreate):
    id: str
    shop_id: str
    analysis_run_id: str | None = None
    upload_batch_id: str | None = None
    status: str
    progress: float
    created_at: datetime

    model_config = {"from_attributes": True}


class DemoShopRead(BaseModel):
    shop: ShopRead
    dashboard: DashboardRead
    experiments: list[ExperimentRead] = Field(default_factory=list)


class EventCreate(BaseModel):
    event_name: str = Field(min_length=1, max_length=120)
    shop_id: str | None = None
    sku_code: str | None = None
    strategy_id: str | None = None
    experiment_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class EventRead(BaseModel):
    id: str
    event_name: str
    anonymous_session_id: str
    shop_id: str | None = None
    sku_code: str | None = None
    strategy_id: str | None = None
    experiment_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
