from __future__ import annotations

from conftest import analyzed_shop, create_shop


def test_analysis_success_detects_expected_core_issues(client, sample_files):
    shop = analyzed_shop(client, sample_files)

    response = client.get(f"/api/shops/{shop['id']}/diagnoses")
    assert response.status_code == 200
    rules = {(item["rule_id"], item["sku_code"]) for item in response.json()}
    expected = {
        ("R001", "PAPER-T001"),
        ("R002", "PAPER-T002"),
        ("R003", "PAPER-T003"),
        ("R004", "PAPER-T004"),
        ("R007", "PAPER-T005"),
        ("R008", "PAPER-T006"),
        ("R006", "PAPER-T008"),
        ("R009", "PAPER-T010"),
    }
    assert expected.issubset(rules)


def test_analysis_without_valid_data_fails_readably(client):
    shop = create_shop(client)

    response = client.post(f"/api/shops/{shop['id']}/analysis", json={"upload_batch_id": "missing-batch"})

    assert response.status_code == 404
    assert "上传批次" in response.json()["detail"]


def test_dashboard_endpoint_uses_analysis_payload(client, sample_files):
    shop = analyzed_shop(client, sample_files)

    response = client.get(f"/api/shops/{shop['id']}/dashboard")

    assert response.status_code == 200
    payload = response.json()
    assert payload["kpis"]["net_sales_revenue"] > 0
    assert payload["kpis"]["loss_sku_count"] >= 1
    assert payload["high_priority_issues"]


def test_sku_and_strategy_endpoints(client, sample_files):
    shop = analyzed_shop(client, sample_files)

    skus = client.get(f"/api/shops/{shop['id']}/skus?sort_by=contribution_profit&order=asc").json()
    strategies = client.get(f"/api/shops/{shop['id']}/strategies").json()
    detail = client.get(f"/api/shops/{shop['id']}/skus/PAPER-T002").json()

    assert skus[0]["contribution_profit"] <= skus[-1]["contribution_profit"]
    assert strategies[0]["priority_score"] >= strategies[-1]["priority_score"]
    assert detail["sku"]["sku_code"] == "PAPER-T002"
    assert detail["diagnoses"]


def test_shop_data_isolation(client, sample_files):
    first = analyzed_shop(client, sample_files)
    second = create_shop(client)

    response = client.get(f"/api/shops/{second['id']}/dashboard")
    first_dashboard = client.get(f"/api/shops/{first['id']}/dashboard")

    assert response.status_code == 404
    assert first_dashboard.status_code == 200
