from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
TEST_DB = ROOT / "backend" / "test_merchlab.db"
os.environ["MERCHLAB_DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["MERCHLAB_DEMO_DATA_DIR"] = str(ROOT / "sample_data")
sys.path.insert(0, str(ROOT / "backend"))

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def sample_files():
    base = ROOT / "sample_data"
    return {
        "sku_operations": base / "sku_operations.csv",
        "sku_costs": base / "sku_costs.csv",
        "refunds_reviews": base / "refunds_reviews.csv",
    }


def create_shop(client: TestClient, use_demo_data: bool = False):
    response = client.post(
        "/api/shops",
        json={
            "name": "测试店铺",
            "platform": "pinduoduo",
            "category": "家清纸品",
            "use_demo_data": use_demo_data,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload_sample_files(client: TestClient, shop_id: str, sample_files: dict[str, Path]):
    with sample_files["sku_operations"].open("rb") as ops, sample_files["sku_costs"].open("rb") as costs, sample_files["refunds_reviews"].open("rb") as refunds:
        response = client.post(
            f"/api/shops/{shop_id}/uploads",
            files={
                "sku_operations": ("sku_operations.csv", ops, "text/csv"),
                "sku_costs": ("sku_costs.csv", costs, "text/csv"),
                "refunds_reviews": ("refunds_reviews.csv", refunds, "text/csv"),
            },
        )
    assert response.status_code == 200, response.text
    return response.json()


def analyzed_shop(client: TestClient, sample_files: dict[str, Path]):
    shop = create_shop(client)
    upload = upload_sample_files(client, shop["id"], sample_files)
    assert upload["validation"]["can_start_analysis"] is True
    run = client.post(f"/api/shops/{shop['id']}/analysis", json={"upload_batch_id": upload["upload_id"]})
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "succeeded"
    return shop
