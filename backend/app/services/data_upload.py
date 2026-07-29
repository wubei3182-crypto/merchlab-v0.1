from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO

import pandas as pd
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models
from app.config import get_settings
from app.schemas import UploadValidationRead
from app.services.io import read_csv_flexible, records_from_dataframe
from app.services.validation import DataValidationService, ValidationPayload


FILE_TYPE_TO_MODEL = {
    "sku_operations": models.SkuDailyMetric,
    "sku_costs": models.SkuCost,
    "refunds_reviews": models.RefundEvent,
}

ALLOWED_CONTENT_TYPES = {"text/csv", "application/csv", "application/vnd.ms-excel", "text/plain"}
SENSITIVE_FIELD_TOKENS = ("手机号", "手机", "电话", "身份证", "收货地址", "详细地址", "address", "phone", "mobile", "id_card", "identity")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_CARD_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")


def jsonable(value):
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def parse_date(value):
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.date()


class DataUploadService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.validator = DataValidationService()

    def create_demo_upload(self, db: Session, shop: models.Shop) -> tuple[str, UploadValidationRead]:
        files = {
            "sku_operations": self.settings.demo_data_dir / "sku_operations.csv",
            "sku_costs": self.settings.demo_data_dir / "sku_costs.csv",
            "refunds_reviews": self.settings.demo_data_dir / "refunds_reviews.csv",
        }
        upload_id = str(uuid.uuid4())
        stored = self._copy_files(shop.id, upload_id, files)
        return self._validate_and_store(db, shop, upload_id, stored)

    def save_uploaded_files(self, db: Session, shop: models.Shop, upload_files: dict[str, tuple[str, BinaryIO, str | None]]) -> tuple[str, UploadValidationRead]:
        upload_id = str(uuid.uuid4())
        batch_dir = self.settings.upload_dir / shop.id / upload_id
        batch_dir.mkdir(parents=True, exist_ok=True)
        stored: dict[str, Path] = {}
        for file_type, (filename, stream, content_type) in upload_files.items():
            self._validate_upload_metadata(filename, content_type)
            path = (batch_dir / f"{file_type}.csv").resolve()
            if batch_dir.resolve() not in path.parents:
                raise HTTPException(status_code=400, detail="文件名不合法。")
            self._copy_with_size_limit(stream, path)
            self._scan_csv_safety(path)
            stored[file_type] = path
        return self._validate_and_store(db, shop, upload_id, stored)

    def validation_for_upload(self, db: Session, upload_id: str, tenant_id: str | None = None) -> UploadValidationRead | None:
        query = db.query(models.DataUpload).filter_by(upload_batch_id=upload_id)
        if tenant_id:
            query = query.filter_by(tenant_id=tenant_id)
        records = query.all()
        if not records:
            return None
        first = records[0].validation_result or {}
        return UploadValidationRead.model_validate(first)

    def delete_shop_data(self, db: Session, shop: models.Shop, delete_shop: bool = False) -> dict[str, int | str]:
        deleted_records = 0
        for model in (
            models.AnalyticsEvent,
            models.DataUpload,
            models.AnalysisRun,
            models.SkuDailyMetric,
            models.SkuCost,
            models.RefundEvent,
            models.SkuAnalysisResult,
            models.Diagnosis,
            models.StrategyCandidate,
            models.ExperimentData,
            models.ExperimentMetric,
            models.ExperimentResult,
            models.Experiment,
        ):
            deleted_records += db.query(model).filter_by(shop_id=shop.id, tenant_id=shop.tenant_id).delete()
        deleted_files = self._delete_upload_dir(shop.id)
        if delete_shop:
            db.delete(shop)
            deleted_records += 1
        else:
            shop.status = "created"
        db.commit()
        return {"shop_id": shop.id, "status": "deleted", "deleted_records": deleted_records, "deleted_files": deleted_files}

    def _validate_upload_metadata(self, filename: str, content_type: str | None) -> None:
        if Path(filename or "").suffix.lower() != ".csv":
            raise HTTPException(status_code=400, detail="只允许上传CSV文件。")
        if content_type and content_type.split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
            raise HTTPException(status_code=400, detail="文件类型不被支持，请上传CSV。")

    def _copy_with_size_limit(self, stream: BinaryIO, path: Path) -> None:
        max_bytes = self.settings.max_upload_mb * 1024 * 1024
        written = 0
        with path.open("wb") as handle:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    handle.close()
                    path.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail=f"单个CSV不能超过{self.settings.max_upload_mb}MB。")
                handle.write(chunk)

    def _scan_csv_safety(self, path: Path) -> None:
        try:
            frame = read_csv_flexible(path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="CSV无法读取，请检查编码和格式。") from exc
        if len(frame) > self.settings.max_upload_rows:
            raise HTTPException(status_code=413, detail=f"单个CSV不能超过{self.settings.max_upload_rows}行。")
        columns = [str(column) for column in frame.columns]
        if any(any(token.lower() in column.lower() for token in SENSITIVE_FIELD_TOKENS) for column in columns):
            raise HTTPException(status_code=400, detail="演示版拒绝包含手机号、身份证号或详细地址等敏感字段的CSV。")
        sample = frame.head(200).astype(str).to_csv(index=False)
        if PHONE_RE.search(sample) or ID_CARD_RE.search(sample):
            raise HTTPException(status_code=400, detail="演示版拒绝包含明显个人敏感信息的CSV。")

    def _delete_upload_dir(self, shop_id: str) -> int:
        root = self.settings.upload_dir.resolve()
        target = (root / shop_id).resolve()
        if root not in target.parents and target != root:
            raise ValueError("上传目录路径非法。")
        if not target.exists():
            return 0
        deleted_files = sum(1 for path in target.rglob("*") if path.is_file())
        shutil.rmtree(target)
        return deleted_files

    def _copy_files(self, shop_id: str, upload_id: str, files: dict[str, Path]) -> dict[str, Path]:
        batch_dir = self.settings.upload_dir / shop_id / upload_id
        batch_dir.mkdir(parents=True, exist_ok=True)
        stored = {}
        for file_type, source in files.items():
            target = batch_dir / source.name
            shutil.copyfile(source, target)
            stored[file_type] = target
        return stored

    def _validate_and_store(self, db: Session, shop: models.Shop, upload_id: str, files: dict[str, Path]) -> tuple[str, UploadValidationRead]:
        payload = ValidationPayload(upload_id=upload_id, shop_id=shop.id, files=files)
        validation = self.validator.validate_files(payload)
        validation_json = validation.model_dump(mode="json")

        for file_type, path in files.items():
            frame = payload.frames.get(file_type)
            row_count = int(len(frame)) if frame is not None else 0
            upload = models.DataUpload(
                shop_id=shop.id,
                tenant_id=shop.tenant_id,
                merchant_id=shop.merchant_id,
                upload_batch_id=upload_id,
                file_type=file_type,
                filename=path.name,
                storage_path=str(path),
                row_count=row_count,
                status="validated" if validation.can_start_analysis else "validation_failed",
                validation_result=validation_json,
            )
            db.add(upload)

        if validation.can_start_analysis:
            self._replace_source_rows(db, shop, upload_id, files)
            shop.status = "data_ready"
        else:
            shop.status = "validation_failed"
        db.commit()
        return upload_id, validation

    def _replace_source_rows(self, db: Session, shop: models.Shop, upload_id: str, files: dict[str, Path]) -> None:
        for file_type, model in FILE_TYPE_TO_MODEL.items():
            if file_type not in files:
                continue
            frame = read_csv_flexible(files[file_type])
            records = records_from_dataframe(frame)
            for raw in records:
                sku_code = str(raw.get("sku_code") or "")
                if file_type == "sku_operations":
                    db.add(model(shop_id=shop.id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, upload_batch_id=upload_id, stat_date=parse_date(raw.get("stat_date")), sku_code=sku_code, raw=jsonable(raw)))
                elif file_type == "sku_costs":
                    db.add(model(shop_id=shop.id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, upload_batch_id=upload_id, effective_date=parse_date(raw.get("effective_date")), sku_code=sku_code, raw=jsonable(raw)))
                else:
                    db.add(model(shop_id=shop.id, tenant_id=shop.tenant_id, merchant_id=shop.merchant_id, upload_batch_id=upload_id, event_date=parse_date(raw.get("event_date")), sku_code=sku_code, event_type=raw.get("event_type"), raw=jsonable(raw)))
