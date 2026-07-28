from __future__ import annotations

from conftest import analyzed_shop


def test_create_experiment_from_strategy(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    strategies = client.get(f"/api/shops/{shop['id']}/strategies").json()
    strategy = next(item for item in strategies if not item["is_disabled"])

    response = client.post(
        f"/api/shops/{shop['id']}/experiments",
        json={
            "strategy_id": strategy["id"],
            "diagnosis_id": strategy["diagnosis_id"],
            "name": "推广计划小预算拆分实验",
            "hypothesis": "降低低效推广后贡献利润提升。",
            "method": "before_after",
            "target_sku": strategy["sku_code"],
            "control_sku": None,
            "start_date": "2026-07-01",
            "end_date": "2026-07-07",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "贡献利润连续3天低于基线。",
            "notes": "V0.1手动复盘。",
        },
    )

    assert response.status_code == 200, response.text
    experiment = response.json()
    assert experiment["target_sku"] == strategy["sku_code"]

    listed = client.get(f"/api/shops/{shop['id']}/experiments")
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_disabled_strategy_cannot_create_experiment(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    strategies = client.get(f"/api/shops/{shop['id']}/strategies").json()
    disabled = next(item for item in strategies if item["is_disabled"])

    response = client.post(
        f"/api/shops/{shop['id']}/experiments",
        json={
            "strategy_id": disabled["id"],
            "name": "直接降价实验",
            "hypothesis": "受限策略不应执行。",
            "method": "before_after",
            "target_sku": disabled["sku_code"],
            "control_sku": None,
            "start_date": "2026-07-01",
            "end_date": "2026-07-07",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "触发限价约束。",
            "notes": "",
        },
    )

    assert response.status_code == 400


def test_delete_shop_data_removes_dashboard_outputs(client, sample_files):
    shop = analyzed_shop(client, sample_files)

    delete_response = client.delete(f"/api/shops/{shop['id']}/data")
    dashboard_response = client.get(f"/api/shops/{shop['id']}/dashboard")

    assert delete_response.status_code == 200
    assert dashboard_response.status_code == 404
