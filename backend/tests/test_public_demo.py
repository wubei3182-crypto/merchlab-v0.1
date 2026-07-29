from __future__ import annotations

from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from app import models
from app.api import routes
from app.database import SessionLocal
from app.services.demo import DemoService
from conftest import create_shop


def test_health_endpoint_reports_database_version_and_environment(client):
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["database"] == "connected"
    assert payload["version"] == "0.1.1"
    assert payload["environment"] in {"local-dev", "public-demo"}


def test_demo_shop_auto_creates_complete_analysis_and_preset_experiments(client, monkeypatch):
    monkeypatch.setattr(routes.settings, "public_demo_mode", True)
    headers = {"X-Demo-Session-ID": "demo-a"}

    response = client.post("/api/demo/shop", headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["shop"]["is_demo"] is True
    assert payload["shop"]["is_temporary"] is True
    assert payload["dashboard"]["is_demo"] is True
    assert payload["dashboard"]["high_priority_issues"]
    assert len(payload["experiments"]) >= 2

    experiments = client.get(f"/api/shops/{payload['shop']['id']}/experiments", headers=headers).json()
    result = client.get(f"/api/experiments/{experiments[0]['id']}/result", headers=headers)
    assert result.status_code == 200
    assert result.json()["recommendation"] in {"expand", "continue"}


def test_public_demo_session_cannot_read_other_session_shop(client, monkeypatch):
    monkeypatch.setattr(routes.settings, "public_demo_mode", True)
    first = client.post("/api/demo/shop", headers={"X-Demo-Session-ID": "session-a"}).json()
    second_headers = {"X-Demo-Session-ID": "session-b"}

    response = client.get(f"/api/shops/{first['shop']['id']}", headers=second_headers)

    assert response.status_code == 404


def test_non_csv_upload_is_rejected(client):
    shop = create_shop(client)
    response = client.post(
        f"/api/shops/{shop['id']}/uploads",
        files={
            "sku_operations": ("ops.txt", BytesIO(b"not,csv\n1,2\n"), "text/plain"),
            "sku_costs": ("sku_costs.csv", BytesIO(b"sku_code,effective_date,unit_purchase_cost\nA,2026-01-01,1\n"), "text/csv"),
        },
    )

    assert response.status_code == 400
    assert "CSV" in response.json()["detail"]


def test_upload_over_5mb_is_rejected(client):
    shop = create_shop(client)
    big = b"sku_code,stat_date,sku_name,units_sold,paid_amount\n" + b"A,2026-01-01,x,1,1\n" * 300000
    response = client.post(
        f"/api/shops/{shop['id']}/uploads",
        files={
            "sku_operations": ("sku_operations.csv", BytesIO(big), "text/csv"),
            "sku_costs": ("sku_costs.csv", BytesIO(b"sku_code,effective_date,unit_purchase_cost\nA,2026-01-01,1\n"), "text/csv"),
        },
    )

    assert response.status_code == 413


def test_path_traversal_filename_is_safely_stored(client, sample_files):
    shop = create_shop(client)
    with sample_files["sku_operations"].open("rb") as ops, sample_files["sku_costs"].open("rb") as costs:
        response = client.post(
            f"/api/shops/{shop['id']}/uploads",
            files={
                "sku_operations": ("../evil.csv", ops, "text/csv"),
                "sku_costs": ("..\\evil_costs.csv", costs, "text/csv"),
            },
        )

    assert response.status_code == 200, response.text
    with SessionLocal() as db:
        uploads = db.query(models.DataUpload).filter_by(shop_id=shop["id"]).all()
        assert uploads
        assert all(Path(upload.filename).name == upload.filename for upload in uploads)


def test_sensitive_columns_are_rejected(client):
    shop = create_shop(client)
    response = client.post(
        f"/api/shops/{shop['id']}/uploads",
        files={
            "sku_operations": ("sku_operations.csv", BytesIO("sku_code,stat_date,sku_name,手机号,units_sold,paid_amount\nA,2026-01-01,x,13800138000,1,1\n".encode()), "text/csv"),
            "sku_costs": ("sku_costs.csv", BytesIO(b"sku_code,effective_date,unit_purchase_cost\nA,2026-01-01,1\n"), "text/csv"),
        },
    )

    assert response.status_code == 400
    assert "敏感" in response.json()["detail"]


def test_expired_demo_cleanup_deletes_database_and_files(client, monkeypatch):
    monkeypatch.setattr(routes.settings, "public_demo_mode", True)
    payload = client.post("/api/demo/shop", headers={"X-Demo-Session-ID": "cleanup-session"}).json()
    shop_id = payload["shop"]["id"]
    with SessionLocal() as db:
        shop = db.query(models.Shop).filter_by(id=shop_id).first()
        assert shop is not None
        shop.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        upload_dir = routes.settings.upload_dir / shop_id
        assert upload_dir.exists()
        db.commit()
        result = DemoService().cleanup_expired_demo_data(db)

    assert result["deleted_shops"] == 1
    assert not upload_dir.exists()
    with SessionLocal() as db:
        assert db.query(models.Shop).filter_by(id=shop_id).first() is None
        assert db.query(models.DataUpload).filter_by(shop_id=shop_id).count() == 0


def test_demo_entry_auto_cleans_expired_shop_and_files(client, monkeypatch):
    monkeypatch.setattr(routes.settings, "public_demo_mode", True)
    with SessionLocal() as db:
        expired = models.Shop(
            tenant_id="demo-session-new-user",
            demo_session_id="expired-session",
            name="过期演示店铺",
            platform="pinduoduo",
            category="家清纸品",
            is_demo=True,
            is_temporary=True,
            expires_at=datetime.now(timezone.utc) - timedelta(hours=2),
            status="analyzed",
        )
        db.add(expired)
        db.commit()
        db.refresh(expired)
        expired_shop_id = expired.id

    expired_dir = routes.settings.upload_dir / expired_shop_id / "old-batch"
    expired_dir.mkdir(parents=True, exist_ok=True)
    (expired_dir / "sku_operations.csv").write_text("sku_code\nPAPER-OLD\n", encoding="utf-8")

    response = client.post("/api/demo/shop", headers={"X-Demo-Session-ID": "new-user-session"})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["shop"]["id"] != expired_shop_id
    assert payload["shop"]["status"] == "analyzed"
    with SessionLocal() as db:
        assert db.query(models.Shop).filter_by(id=expired_shop_id).first() is None
    assert not (routes.settings.upload_dir / expired_shop_id).exists()


def test_analytics_event_is_written_without_raw_upload_content(client):
    shop = create_shop(client)
    response = client.post(
        "/api/events",
        headers={"X-Demo-Session-ID": "events-session"},
        json={
            "event_name": "csv_upload_started",
            "shop_id": shop["id"],
            "metadata": {"raw_csv_content": "sku_code,phone\nA,13800138000", "step": "upload"},
        },
    )

    assert response.status_code == 200
    with SessionLocal() as db:
        event = db.query(models.AnalyticsEvent).filter_by(id=response.json()["id"]).first()
        assert event is not None
        assert event.metadata_json == {"step": "upload"}


def test_cors_allows_local_frontend(client):
    response = client.options(
        "/api/shops",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
