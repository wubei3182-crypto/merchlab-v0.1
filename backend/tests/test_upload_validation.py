from __future__ import annotations

from pathlib import Path

from conftest import create_shop, upload_sample_files


def test_file_upload_endpoint_validates_three_csv_files(client, sample_files):
    shop = create_shop(client)
    result = upload_sample_files(client, shop["id"], sample_files)
    validation = result["validation"]

    assert result["status"] == "validated"
    assert validation["can_start_analysis"] is True
    assert len(validation["files"]) == 3
    assert validation["files"][0]["row_count"] > 0
    assert validation["blocking_errors"] == []


def test_validation_endpoint_returns_saved_result(client, sample_files):
    shop = create_shop(client)
    result = upload_sample_files(client, shop["id"], sample_files)

    response = client.get(f"/api/uploads/{result['upload_id']}/validation")

    assert response.status_code == 200
    assert response.json()["upload_id"] == result["upload_id"]


def test_missing_required_field_blocks_analysis(client, sample_files, tmp_path: Path):
    broken = tmp_path / "broken_ops.csv"
    text = sample_files["sku_operations"].read_text(encoding="utf-8")
    broken.write_text(text.replace("sku_code,", ""), encoding="utf-8")
    shop = create_shop(client)

    with broken.open("rb") as ops, sample_files["sku_costs"].open("rb") as costs, sample_files["refunds_reviews"].open("rb") as refunds:
        response = client.post(
            f"/api/shops/{shop['id']}/uploads",
            files={
                "sku_operations": ("broken_ops.csv", ops, "text/csv"),
                "sku_costs": ("sku_costs.csv", costs, "text/csv"),
                "refunds_reviews": ("refunds_reviews.csv", refunds, "text/csv"),
            },
        )

    assert response.status_code == 200
    assert response.json()["validation"]["can_start_analysis"] is False
    assert response.json()["validation"]["blocking_errors"]
