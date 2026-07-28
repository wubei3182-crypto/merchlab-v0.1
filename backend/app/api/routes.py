from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy.orm import Session

from app import models
from app.database import get_db
from app.schemas import (
    AnalysisRunRead,
    DashboardRead,
    DiagnosisRead,
    ExperimentCreate,
    ExperimentRead,
    ShopCreate,
    ShopRead,
    SkuRead,
    StrategyRead,
    UploadRead,
    UploadValidationRead,
)
from app.services.analysis_engine import AnalysisEngineService
from app.services.data_upload import DataUploadService
from app.services.experiment import ExperimentService
from app.services.report import ReportService


router = APIRouter(prefix="/api")


def get_shop_or_404(db: Session, shop_id: str) -> models.Shop:
    shop = db.get(models.Shop, shop_id)
    if not shop:
        raise HTTPException(status_code=404, detail="店铺不存在。")
    return shop


@router.post("/shops", response_model=ShopRead)
def create_shop(payload: ShopCreate, db: Session = Depends(get_db)):
    shop = models.Shop(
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
        DataUploadService().create_demo_upload(db, shop)
        run = models.AnalysisRun(shop_id=shop.id, status="pending")
        db.add(run)
        db.commit()
        AnalysisEngineService().run(db, shop, run)
        db.refresh(shop)
    return shop


@router.get("/shops", response_model=list[ShopRead])
def list_shops(db: Session = Depends(get_db)):
    return db.query(models.Shop).order_by(models.Shop.created_at.desc()).all()


@router.get("/shops/{shop_id}", response_model=ShopRead)
def get_shop(shop_id: str, db: Session = Depends(get_db)):
    return get_shop_or_404(db, shop_id)


@router.post("/shops/{shop_id}/uploads", response_model=UploadRead)
def upload_data(
    shop_id: str,
    sku_operations: UploadFile = File(...),
    sku_costs: UploadFile = File(...),
    refunds_reviews: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    shop = get_shop_or_404(db, shop_id)
    upload_id, validation = DataUploadService().save_uploaded_files(
        db,
        shop,
        {
            "sku_operations": (sku_operations.filename or "sku_operations.csv", sku_operations.file),
            "sku_costs": (sku_costs.filename or "sku_costs.csv", sku_costs.file),
            "refunds_reviews": (refunds_reviews.filename or "refunds_reviews.csv", refunds_reviews.file),
        },
    )
    return UploadRead(
        upload_id=upload_id,
        shop_id=shop_id,
        status="validated" if validation.can_start_analysis else "validation_failed",
        validation=validation,
    )


@router.get("/uploads/{upload_id}/validation", response_model=UploadValidationRead)
def get_upload_validation(upload_id: str, db: Session = Depends(get_db)):
    validation = DataUploadService().validation_for_upload(db, upload_id)
    if not validation:
        raise HTTPException(status_code=404, detail="上传记录不存在。")
    return validation


@router.post("/shops/{shop_id}/analysis", response_model=AnalysisRunRead)
def run_analysis(shop_id: str, db: Session = Depends(get_db)):
    shop = get_shop_or_404(db, shop_id)
    source_count = db.query(models.SkuDailyMetric).filter_by(shop_id=shop_id).count()
    cost_count = db.query(models.SkuCost).filter_by(shop_id=shop_id).count()
    if source_count == 0 or cost_count == 0:
        raise HTTPException(status_code=400, detail="请先上传并通过校验三份CSV。")
    run = models.AnalysisRun(shop_id=shop_id, status="pending")
    db.add(run)
    db.commit()
    run = AnalysisEngineService().run(db, shop, run)
    return run


@router.get("/analysis/{analysis_id}/status", response_model=AnalysisRunRead)
def get_analysis_status(analysis_id: str, db: Session = Depends(get_db)):
    run = db.get(models.AnalysisRun, analysis_id)
    if not run:
        raise HTTPException(status_code=404, detail="分析任务不存在。")
    return run


def latest_successful_run(db: Session, shop_id: str) -> models.AnalysisRun:
    run = db.query(models.AnalysisRun).filter_by(shop_id=shop_id, status="succeeded").order_by(models.AnalysisRun.created_at.desc()).first()
    if not run:
        raise HTTPException(status_code=404, detail="暂无成功分析结果。")
    return run


@router.get("/shops/{shop_id}/dashboard", response_model=DashboardRead)
def get_dashboard(shop_id: str, db: Session = Depends(get_db)):
    get_shop_or_404(db, shop_id)
    run = latest_successful_run(db, shop_id)
    return run.summary


@router.get("/shops/{shop_id}/skus", response_model=list[SkuRead])
def list_skus(
    shop_id: str,
    sort_by: str = Query("contribution_profit"),
    order: str = Query("asc", pattern="^(asc|desc)$"),
    risk_type: str | None = None,
    sku_segment: str | None = None,
    db: Session = Depends(get_db),
):
    get_shop_or_404(db, shop_id)
    query = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop_id)
    if risk_type:
        query = query.filter(models.SkuAnalysisResult.risk_type == risk_type)
    if sku_segment:
        query = query.filter(models.SkuAnalysisResult.sku_segment == sku_segment)
    sort_column = getattr(models.SkuAnalysisResult, sort_by, models.SkuAnalysisResult.contribution_profit)
    query = query.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
    return query.all()


@router.get("/shops/{shop_id}/skus/{sku_code}", response_model=dict)
def get_sku_detail(shop_id: str, sku_code: str, db: Session = Depends(get_db)):
    get_shop_or_404(db, shop_id)
    sku = db.query(models.SkuAnalysisResult).filter_by(shop_id=shop_id, sku_code=sku_code).first()
    if not sku:
        raise HTTPException(status_code=404, detail="SKU不存在。")
    diagnoses = db.query(models.Diagnosis).filter_by(shop_id=shop_id, sku_code=sku_code).all()
    strategies = db.query(models.StrategyCandidate).filter_by(shop_id=shop_id, sku_code=sku_code).order_by(models.StrategyCandidate.priority_score.desc()).all()
    trend = db.query(models.SkuDailyMetric).filter_by(shop_id=shop_id, sku_code=sku_code).all()
    costs = db.query(models.SkuCost).filter_by(shop_id=shop_id, sku_code=sku_code).all()
    return {
        "sku": SkuRead.model_validate(sku).model_dump(mode="json"),
        "diagnoses": [DiagnosisRead.model_validate(item).model_dump(mode="json") for item in diagnoses],
        "strategies": [StrategyRead.model_validate(item).model_dump(mode="json") for item in strategies],
        "daily_metrics": [item.raw for item in trend],
        "costs": [item.raw for item in costs],
    }


@router.get("/shops/{shop_id}/diagnoses", response_model=list[DiagnosisRead])
def list_diagnoses(shop_id: str, severity: str | None = None, sku_code: str | None = None, db: Session = Depends(get_db)):
    get_shop_or_404(db, shop_id)
    query = db.query(models.Diagnosis).filter_by(shop_id=shop_id)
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
    db: Session = Depends(get_db),
):
    get_shop_or_404(db, shop_id)
    query = db.query(models.StrategyCandidate).filter_by(shop_id=shop_id)
    if sku_code:
        query = query.filter(models.StrategyCandidate.sku_code == sku_code)
    if issue_type:
        query = query.filter(models.StrategyCandidate.issue_type == issue_type)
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
def create_experiment(shop_id: str, payload: ExperimentCreate, db: Session = Depends(get_db)):
    get_shop_or_404(db, shop_id)
    if payload.strategy_id:
        strategy = db.get(models.StrategyCandidate, payload.strategy_id)
        if strategy and strategy.is_disabled:
            raise HTTPException(status_code=400, detail=strategy.disabled_reason or "该策略受商品约束限制，不能创建实验。")
    return ExperimentService().create(db, shop_id, payload)


@router.get("/shops/{shop_id}/experiments", response_model=list[ExperimentRead])
def list_experiments(shop_id: str, db: Session = Depends(get_db)):
    get_shop_or_404(db, shop_id)
    return db.query(models.Experiment).filter_by(shop_id=shop_id).order_by(models.Experiment.created_at.desc()).all()


@router.get("/experiments/{experiment_id}", response_model=ExperimentRead)
def get_experiment(experiment_id: str, db: Session = Depends(get_db)):
    experiment = db.get(models.Experiment, experiment_id)
    if not experiment:
        raise HTTPException(status_code=404, detail="实验不存在。")
    return experiment


@router.get("/shops/{shop_id}/report")
def export_report(shop_id: str, format: str = Query("html", pattern="^(html|csv)$"), db: Session = Depends(get_db)):
    shop = get_shop_or_404(db, shop_id)
    service = ReportService()
    if format == "csv":
        return Response(service.build_strategy_csv(db, shop_id), media_type="text/csv; charset=utf-8")
    return Response(service.build_html(db, shop), media_type="text/html; charset=utf-8")


@router.delete("/shops/{shop_id}/data")
def delete_shop_data(shop_id: str, db: Session = Depends(get_db)):
    shop = get_shop_or_404(db, shop_id)
    DataUploadService().delete_shop_data(db, shop)
    return {"shop_id": shop_id, "status": "deleted"}
