from __future__ import annotations

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from sqlalchemy import case
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.database import get_db
from app.schemas import (
    AnalysisRunCreate,
    AnalysisRunRead,
    DashboardRead,
    DemoShopRead,
    DiagnosisRead,
    EventCreate,
    EventRead,
    ExperimentCreate,
    ExperimentResultRead,
    ExperimentRead,
    ExperimentUpdate,
    ManualExperimentResultCreate,
    ShopCreate,
    ShopRead,
    SkuRead,
    StrategyRead,
    UploadRead,
    UploadValidationRead,
)
from app.services.analytics import AnalyticsService
from app.services.analysis_engine import AnalysisEngineService
from app.services.data_upload import DataUploadService
from app.services.demo import DemoService
from app.services.experiment import ExperimentService
from app.services.report import ReportService


router = APIRouter(prefix="/api")
settings = get_settings()


def get_current_tenant(x_tenant_id: str = Header(default="local-dev"), x_demo_session_id: str | None = Header(default=None)) -> str:
    if settings.public_demo_mode and (not x_tenant_id or x_tenant_id == settings.default_tenant_id) and x_demo_session_id:
        return f"public-demo-{x_demo_session_id.strip()[:80]}"
    return x_tenant_id.strip() or "local-dev"


def get_anonymous_session_id(x_demo_session_id: str | None = Header(default=None)) -> str:
    return (x_demo_session_id or "local-dev").strip()[:120] or "local-dev"


def get_shop_or_404(db: Session, shop_id: str, tenant_id: str) -> models.Shop:
    shop = db.query(models.Shop).filter_by(id=shop_id, tenant_id=tenant_id).first()
    if not shop:
        raise HTTPException(status_code=404, detail="店铺不存在。")
    return shop


def get_experiment_or_404(db: Session, experiment_id: str, tenant_id: str) -> models.Experiment:
    experiment = db.query(models.Experiment).filter_by(id=experiment_id, tenant_id=tenant_id).first()
    if not experiment:
        raise HTTPException(status_code=404, detail="实验不存在。")
    return experiment


@router.post("/shops", response_model=ShopRead)
def create_shop(payload: ShopCreate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    if settings.public_demo_mode and not payload.use_demo_data:
        created = db.query(models.Shop).filter_by(tenant_id=tenant_id, is_demo=False).count()
        if created >= settings.max_demo_shops_per_session:
            raise HTTPException(status_code=429, detail="演示环境创建店铺次数已达上限，请使用一键演示店铺。")
    shop = models.Shop(
        tenant_id=tenant_id,
        name=payload.name,
        platform=payload.platform,
        category=payload.category,
        merchant_id=payload.merchant_id,
        is_demo=payload.use_demo_data,
        status="created",
    )
    db.add(shop)
    db.commit()
    db.refresh(shop)
    if payload.use_demo_data:
        upload_id, _validation = DataUploadService().create_demo_upload(db, shop)
        run = models.AnalysisRun(shop_id=shop.id, tenant_id=tenant_id, merchant_id=shop.merchant_id, upload_batch_id=upload_id, status="pending")
        db.add(run)
        db.commit()
        AnalysisEngineService().run(db, shop, run)
        db.refresh(shop)
    return shop


@router.get("/shops", response_model=list[ShopRead])
def list_shops(db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    return db.query(models.Shop).filter_by(tenant_id=tenant_id).order_by(models.Shop.created_at.desc()).all()


@router.get("/shops/{shop_id}", response_model=ShopRead)
def get_shop(shop_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    return get_shop_or_404(db, shop_id, tenant_id)


@router.post("/shops/{shop_id}/uploads", response_model=UploadRead)
def upload_data(
    shop_id: str,
    sku_operations: UploadFile = File(...),
    sku_costs: UploadFile = File(...),
    refunds_reviews: UploadFile | None = File(None),
    db: Session = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant),
):
    shop = get_shop_or_404(db, shop_id, tenant_id)
    upload_id, validation = DataUploadService().save_uploaded_files(
        db,
        shop,
        {
            "sku_operations": (sku_operations.filename or "sku_operations.csv", sku_operations.file, sku_operations.content_type),
            "sku_costs": (sku_costs.filename or "sku_costs.csv", sku_costs.file, sku_costs.content_type),
            **({"refunds_reviews": (refunds_reviews.filename or "refunds_reviews.csv", refunds_reviews.file, refunds_reviews.content_type)} if refunds_reviews else {}),
        },
    )
    return UploadRead(
        upload_id=upload_id,
        shop_id=shop_id,
        status="validated" if validation.can_start_analysis else "validation_failed",
        validation=validation,
    )


@router.get("/uploads/{upload_id}/validation", response_model=UploadValidationRead)
def get_upload_validation(upload_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    if not db.query(models.DataUpload).filter_by(upload_batch_id=upload_id, tenant_id=tenant_id).first():
        raise HTTPException(status_code=404, detail="上传记录不存在。")
    validation = DataUploadService().validation_for_upload(db, upload_id, tenant_id)
    if not validation:
        raise HTTPException(status_code=404, detail="上传记录不存在。")
    return validation


@router.post("/shops/{shop_id}/analysis", response_model=AnalysisRunRead)
def run_analysis(shop_id: str, payload: AnalysisRunCreate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    shop = get_shop_or_404(db, shop_id, tenant_id)
    uploads = db.query(models.DataUpload).filter_by(shop_id=shop_id, tenant_id=tenant_id, upload_batch_id=payload.upload_batch_id).all()
    if not uploads:
        raise HTTPException(status_code=404, detail="上传批次不存在。")
    if any(item.status != "validated" for item in uploads):
        raise HTTPException(status_code=400, detail="该上传批次未通过校验，不能启动分析。")
    run = models.AnalysisRun(shop_id=shop_id, tenant_id=tenant_id, merchant_id=shop.merchant_id, upload_batch_id=payload.upload_batch_id, status="pending")
    db.add(run)
    db.commit()
    run = AnalysisEngineService().run(db, shop, run)
    return run


@router.get("/analysis/{analysis_id}/status", response_model=AnalysisRunRead)
def get_analysis_status(analysis_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    run = db.query(models.AnalysisRun).filter_by(id=analysis_id, tenant_id=tenant_id).first()
    if not run:
        raise HTTPException(status_code=404, detail="分析任务不存在。")
    return run


def latest_successful_run(db: Session, shop_id: str, tenant_id: str) -> models.AnalysisRun:
    run = db.query(models.AnalysisRun).filter_by(shop_id=shop_id, tenant_id=tenant_id, status="succeeded").order_by(models.AnalysisRun.created_at.desc()).first()
    if not run:
        raise HTTPException(status_code=404, detail="暂无成功分析结果。")
    return run


@router.get("/shops/{shop_id}/dashboard", response_model=DashboardRead)
def get_dashboard(shop_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    get_shop_or_404(db, shop_id, tenant_id)
    run = latest_successful_run(db, shop_id, tenant_id)
    AnalyticsService().record(db, event_name="dashboard_viewed", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=shop_id)
    return run.summary


@router.get("/shops/{shop_id}/skus", response_model=list[SkuRead])
def list_skus(
    shop_id: str,
    sort_by: str = Query("contribution_profit"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    risk_type: str | None = None,
    sku_segment: str | None = None,
    db: Session = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant),
):
    get_shop_or_404(db, shop_id, tenant_id)
    query = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop_id, tenant_id=tenant_id)
    if risk_type:
        query = query.filter(models.SkuAnalysisResult.risk_type == risk_type)
    if sku_segment:
        query = query.filter(models.SkuAnalysisResult.sku_segment == sku_segment)
    sort_column = getattr(models.SkuAnalysisResult, sort_by, models.SkuAnalysisResult.contribution_profit)
    if sort_by in {"contribution_profit", "contribution_margin", "unit_contribution_profit"}:
        query = query.order_by(case((models.SkuAnalysisResult.profit_status == "calculated", 0), else_=1), sort_column.desc() if order == "desc" else sort_column.asc())
    else:
        query = query.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    return query.all()


@router.get("/shops/{shop_id}/skus/{sku_code}", response_model=dict)
def get_sku_detail(shop_id: str, sku_code: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    get_shop_or_404(db, shop_id, tenant_id)
    sku = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop_id, tenant_id=tenant_id, sku_code=sku_code).first()
    if not sku:
        raise HTTPException(status_code=404, detail="SKU不存在。")
    AnalyticsService().record(db, event_name="sku_detail_viewed", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=shop_id, sku_code=sku_code)
    diagnoses = db.query(models.Diagnosis).filter_by(shop_id=shop_id, tenant_id=tenant_id, sku_code=sku_code).all()
    strategies = db.query(models.StrategyCandidate).filter_by(shop_id=shop_id, tenant_id=tenant_id, sku_code=sku_code).order_by(models.StrategyCandidate.priority_score.desc()).all()
    trend = db.query(models.SkuDailyMetric).filter_by(shop_id=shop_id, tenant_id=tenant_id, sku_code=sku_code).all()
    costs = db.query(models.SkuCost).filter_by(shop_id=shop_id, tenant_id=tenant_id, sku_code=sku_code).all()
    return {
        "sku": SkuRead.model_validate(sku).model_dump(mode="json"),
        "diagnoses": [DiagnosisRead.model_validate(item).model_dump(mode="json") for item in diagnoses],
        "strategies": [StrategyRead.model_validate(item).model_dump(mode="json") for item in strategies],
        "daily_metrics": [item.raw for item in trend],
        "costs": [item.raw for item in costs],
    }


@router.get("/shops/{shop_id}/diagnoses", response_model=list[DiagnosisRead])
def list_diagnoses(shop_id: str, severity: str | None = None, sku_code: str | None = None, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    get_shop_or_404(db, shop_id, tenant_id)
    AnalyticsService().record(db, event_name="diagnosis_viewed", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=shop_id, sku_code=sku_code)
    query = db.query(models.Diagnosis).filter_by(shop_id=shop_id, tenant_id=tenant_id)
    if severity:
        query = query.filter(models.Diagnosis.severity == severity)
    if sku_code:
        query = query.filter(models.Diagnosis.sku_code == sku_code)
    return query.order_by(models.Diagnosis.severity.asc(), models.Diagnosis.created_at.desc()).all()


@router.get("/shops/{shop_id}/strategies", response_model=list[StrategyRead])
def list_strategies(
    shop_id: str,
    sku_code: str | None = None,
    issue_type: str | None = None,
    preference: str | None = Query(None, pattern="^(low_risk|fast|high_profit)$"),
    action_type: str | None = None,
    executable: bool | None = None,
    db: Session = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant),
    session_id: str = Depends(get_anonymous_session_id),
):
    get_shop_or_404(db, shop_id, tenant_id)
    AnalyticsService().record(db, event_name="strategy_viewed", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=shop_id, sku_code=sku_code, metadata={"preference": preference or "", "action_type": action_type or ""})
    query = db.query(models.StrategyCandidate).filter_by(shop_id=shop_id, tenant_id=tenant_id)
    if sku_code:
        query = query.filter(models.StrategyCandidate.sku_code == sku_code)
    if issue_type:
        query = query.filter(models.StrategyCandidate.issue_type == issue_type)
    if action_type:
        query = query.filter(models.StrategyCandidate.action_type == action_type)
    if executable is not None:
        query = query.filter(models.StrategyCandidate.is_disabled.is_(not executable))
    if preference == "low_risk":
        query = query.order_by(models.StrategyCandidate.risk_penalty.asc(), models.StrategyCandidate.priority_score.desc())
    elif preference == "fast":
        query = query.order_by(models.StrategyCandidate.speed.desc(), models.StrategyCandidate.priority_score.desc())
    elif preference == "high_profit":
        query = query.order_by(models.StrategyCandidate.expected_impact.desc(), models.StrategyCandidate.priority_score.desc())
    else:
        query = query.order_by(models.StrategyCandidate.priority_score.desc())
    return query.all()


@router.post("/shops/{shop_id}/experiments", response_model=ExperimentRead)
def create_experiment(shop_id: str, payload: ExperimentCreate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    shop = get_shop_or_404(db, shop_id, tenant_id)
    experiment = ExperimentService().create(db, shop, payload)
    AnalyticsService().record(db, event_name="experiment_created", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=shop_id, sku_code=experiment.target_sku, strategy_id=experiment.strategy_id, experiment_id=experiment.id)
    return experiment


@router.get("/shops/{shop_id}/experiments", response_model=list[ExperimentRead])
def list_experiments(shop_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    get_shop_or_404(db, shop_id, tenant_id)
    return db.query(models.Experiment).filter_by(shop_id=shop_id, tenant_id=tenant_id).order_by(models.Experiment.created_at.desc()).all()


@router.get("/experiments/{experiment_id}", response_model=ExperimentRead)
def get_experiment(experiment_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    return get_experiment_or_404(db, experiment_id, tenant_id)


@router.patch("/experiments/{experiment_id}", response_model=ExperimentRead)
def update_experiment(experiment_id: str, payload: ExperimentUpdate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    experiment = get_experiment_or_404(db, experiment_id, tenant_id)
    shop = get_shop_or_404(db, experiment.shop_id, tenant_id)
    return ExperimentService().update(db, shop, experiment, payload)


@router.post("/experiments/{experiment_id}/start", response_model=ExperimentRead)
def start_experiment(experiment_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    return ExperimentService().start(db, get_experiment_or_404(db, experiment_id, tenant_id))


@router.post("/experiments/{experiment_id}/stop", response_model=ExperimentRead)
def stop_experiment(experiment_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    return ExperimentService().stop(db, get_experiment_or_404(db, experiment_id, tenant_id))


@router.post("/experiments/{experiment_id}/results/manual")
def save_manual_experiment_result(experiment_id: str, payload: ManualExperimentResultCreate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    experiment = get_experiment_or_404(db, experiment_id, tenant_id)
    result = ExperimentService().save_manual_result(db, experiment, payload)
    return {"experiment_id": experiment_id, "result_id": result.id, "status": experiment.status, "result": result.metric_values}


@router.post("/experiments/{experiment_id}/data")
def upload_experiment_data(
    experiment_id: str,
    phase: str = Query("treatment", pattern="^(baseline|treatment)$"),
    group: str = Query("target", pattern="^(target|control)$"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    tenant_id: str = Depends(get_current_tenant),
):
    experiment = get_experiment_or_404(db, experiment_id, tenant_id)
    rows = ExperimentService().save_experiment_data(db, experiment, file.filename or "experiment_data.csv", file.file, phase, group, file.content_type)
    return {"experiment_id": experiment_id, "rows": rows, "phase": phase, "group": group}


@router.post("/experiments/{experiment_id}/analyze", response_model=ExperimentResultRead)
def analyze_experiment(experiment_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    experiment = get_experiment_or_404(db, experiment_id, tenant_id)
    return ExperimentService().analyze(db, experiment)


@router.get("/experiments/{experiment_id}/result", response_model=ExperimentResultRead)
def get_experiment_result(experiment_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    experiment = get_experiment_or_404(db, experiment_id, tenant_id)
    AnalyticsService().record(db, event_name="experiment_result_viewed", anonymous_session_id=session_id, tenant_id=tenant_id, shop_id=experiment.shop_id, sku_code=experiment.target_sku, experiment_id=experiment.id)
    return ExperimentService().latest_result(db, experiment)


@router.get("/shops/{shop_id}/report")
def export_report(shop_id: str, format: str = Query("html", pattern="^(html|csv)$"), db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    shop = get_shop_or_404(db, shop_id, tenant_id)
    service = ReportService()
    if format == "csv":
        return Response(service.build_strategy_csv(db, shop_id, tenant_id), media_type="text/csv; charset=utf-8")
    return Response(service.build_html(db, shop), media_type="text/html; charset=utf-8")


@router.delete("/shops/{shop_id}/data")
def delete_shop_data(shop_id: str, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant)):
    shop = get_shop_or_404(db, shop_id, tenant_id)
    if settings.public_demo_mode and not shop.is_demo:
        raise HTTPException(status_code=403, detail="公网演示环境不允许删除非演示店铺数据。")
    return DataUploadService().delete_shop_data(db, shop)


@router.post("/demo/shop", response_model=DemoShopRead)
def enter_demo_shop(db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    shop = DemoService().get_or_create_demo_shop(db, tenant_id, session_id)
    dashboard = latest_successful_run(db, shop.id, tenant_id).summary
    experiments = db.query(models.Experiment).filter_by(shop_id=shop.id, tenant_id=tenant_id).order_by(models.Experiment.created_at.desc()).all()
    return {"shop": shop, "dashboard": dashboard, "experiments": experiments}


@router.post("/demo/reset")
def reset_demo_shop(db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    return DemoService().reset_demo_shop(db, tenant_id, session_id)


@router.post("/events", response_model=EventRead)
def record_event(payload: EventCreate, db: Session = Depends(get_db), tenant_id: str = Depends(get_current_tenant), session_id: str = Depends(get_anonymous_session_id)):
    shop_id = payload.shop_id
    if payload.shop_id:
        get_shop_or_404(db, payload.shop_id, tenant_id)
    return AnalyticsService().record(
        db,
        event_name=payload.event_name,
        anonymous_session_id=session_id,
        tenant_id=tenant_id,
        shop_id=shop_id,
        sku_code=payload.sku_code,
        strategy_id=payload.strategy_id,
        experiment_id=payload.experiment_id,
        metadata=payload.metadata,
    )
