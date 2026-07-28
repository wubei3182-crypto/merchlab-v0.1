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
    status: str
    error_step: str | None = None
    error_message: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"from_attributes": True}


class DashboardRead(BaseModel):
    shop_id: str
    analysis_id: str
    is_demo: bool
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
    contribution_profit: float
    contribution_margin: float
    unit_contribution_profit: float
    ad_roas: float
    refund_loss_rate: float
    inventory_days: float
    sku_segment: str
    risk_type: str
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
    issue_type: str
    strategy_name: str
    priority_score: float
    expected_impact: float
    data_confidence: float
    feasibility: float
    speed: float
    risk_penalty: float
    constraint_fit: float
    is_disabled: bool
    disabled_reason: str | None
    reason: str
    recommended_action: str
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


class ExperimentRead(ExperimentCreate):
    id: str
    shop_id: str
    status: str
    progress: float
    created_at: datetime

    model_config = {"from_attributes": True}
