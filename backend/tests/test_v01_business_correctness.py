from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app.services.cost_resolver import CostResolver
from conftest import analyzed_shop, create_shop, upload_sample_files


def _shift_csv_dates(source: Path, target: Path, columns: list[str]) -> None:
    frame = pd.read_csv(source)
    for column in columns:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column]) + pd.DateOffset(months=9)
    frame.to_csv(target, index=False)


def test_shifted_dates_still_detect_core_issues(client, sample_files, tmp_path: Path):
    shifted = {
        "sku_operations": tmp_path / "ops.csv",
        "sku_costs": tmp_path / "costs.csv",
        "refunds_reviews": tmp_path / "refunds.csv",
    }
    _shift_csv_dates(sample_files["sku_operations"], shifted["sku_operations"], ["stat_date"])
    _shift_csv_dates(sample_files["sku_costs"], shifted["sku_costs"], ["effective_date"])
    _shift_csv_dates(sample_files["refunds_reviews"], shifted["refunds_reviews"], ["event_date"])
    shop = analyzed_shop(client, shifted)

    diagnoses = client.get(f"/api/shops/{shop['id']}/diagnoses").json()
    rules = {(item["rule_id"], item["sku_code"]) for item in diagnoses}
    assert {
        ("R001", "PAPER-T001"),
        ("R002", "PAPER-T002"),
        ("R003", "PAPER-T003"),
        ("R004", "PAPER-T004"),
        ("R007", "PAPER-T005"),
        ("R008", "PAPER-T006"),
        ("R006", "PAPER-T008"),
        ("R009", "PAPER-T010"),
    }.issubset(rules)
    assert all("2027-03" in item["analysis_window"] for item in diagnoses if item["rule_id"] in {"R001", "R002", "R003", "R004", "R006", "R007", "R008", "R009"})


def test_business_rules_do_not_contain_fixed_june_2026_dates():
    text = Path("backend/app/services/analysis_engine.py").read_text(encoding="utf-8")
    assert "2026-06" not in text


def test_cost_resolver_uses_effective_date_not_future_cost():
    ops = pd.DataFrame({"stat_date": ["2026-06-10", "2026-06-20"], "sku_code": ["A", "A"], "units_sold": [1, 1]})
    costs = pd.DataFrame({
        "sku_code": ["A", "A"],
        "cost_mode": ["fixed", "fixed"],
        "effective_date": ["2026-06-01", "2026-06-16"],
        "unit_purchase_cost": [20, 22],
    })
    resolved = CostResolver().resolve_daily_costs(ops, costs)
    assert list(resolved["product_cost_estimated_unit"]) == [20, 22]


def test_range_and_batch_costs_are_calculated_explainably():
    range_ops = pd.DataFrame({"stat_date": ["2026-06-10"], "sku_code": ["R"], "units_sold": [2]})
    range_costs = pd.DataFrame({"sku_code": ["R"], "cost_mode": ["range"], "effective_date": ["2026-06-01"], "unit_purchase_cost": [10], "cost_lower_bound": [8], "cost_upper_bound": [12]})
    range_resolved = CostResolver().resolve_daily_costs(range_ops, range_costs)
    assert range_resolved.loc[0, "product_cost_low_unit"] == 8
    assert range_resolved.loc[0, "product_cost_high_unit"] == 12

    batch_ops = pd.DataFrame({"stat_date": ["2026-06-20"], "sku_code": ["B"], "units_sold": [1]})
    batch_costs = pd.DataFrame({
        "sku_code": ["B", "B"],
        "cost_mode": ["batch", "batch"],
        "effective_date": ["2026-06-01", "2026-06-16"],
        "batch_quantity": [100, 300],
        "unit_purchase_cost": [10, 14],
    })
    batch_resolved = CostResolver().resolve_daily_costs(batch_ops, batch_costs)
    assert batch_resolved.loc[0, "product_cost_estimated_unit"] == pytest.approx(13.0, abs=0.01)


def test_rebate_and_platform_fee_basis(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    sku = client.get(f"/api/shops/{shop['id']}/skus/PAPER-T010").json()["sku"]
    assert sku["raw"]["platform_fee"] == pytest.approx((sku["raw"]["paid_amount"] + sku["raw"].get("platform_subsidy_amount", 0)) * 0.006, abs=0.01)
    assert sku["raw"]["contribution_profit"] < sku["raw"]["expected_contribution_profit"]


def test_r009_has_disabled_discount_and_executable_non_price_strategies(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    strategies = [item for item in client.get(f"/api/shops/{shop['id']}/strategies").json() if item["sku_code"] == "PAPER-T010"]
    assert any(item["strategy_code"] == "R009-DIRECT-DISCOUNT" and item["is_disabled"] for item in strategies)
    executable = [item for item in strategies if not item["is_disabled"] and item["action_type"] != "price"]
    assert len(executable) >= 2

    strategy = executable[0]
    response = client.post(
        f"/api/shops/{shop['id']}/experiments",
        json={
            "strategy_id": strategy["id"],
            "diagnosis_id": strategy["diagnosis_id"],
            "name": "非价格策略实验",
            "hypothesis": "内容优化改善转化。",
            "method": strategy["recommended_experiment_method"],
            "target_sku": strategy["sku_code"],
            "control_sku": "PAPER-T007" if strategy["recommended_experiment_method"] == "control_sku" else None,
            "start_date": "2026-07-01",
            "end_date": "2026-07-07",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "护栏恶化即停止。",
        },
    )
    assert response.status_code == 200, response.text


def test_control_sku_and_date_validation(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    strategy = next(item for item in client.get(f"/api/shops/{shop['id']}/strategies").json() if not item["is_disabled"])
    payload = {
        "strategy_id": strategy["id"],
        "diagnosis_id": strategy["diagnosis_id"],
        "name": "对照实验",
        "hypothesis": "验证净效果。",
        "method": "control_sku",
        "target_sku": strategy["sku_code"],
        "start_date": "2026-07-07",
        "end_date": "2026-07-01",
        "core_metric": "贡献利润",
        "guardrail_metric": "退款损失率",
        "stop_condition": "停止条件。",
    }
    assert client.post(f"/api/shops/{shop['id']}/experiments", json={**payload, "end_date": "2026-07-10"}).status_code == 422
    assert client.post(f"/api/shops/{shop['id']}/experiments", json={**payload, "control_sku": "PAPER-T007"}).status_code == 422


def test_manual_experiment_result_and_guardrail_decision(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    strategy = next(item for item in client.get(f"/api/shops/{shop['id']}/strategies").json() if not item["is_disabled"])
    experiment = client.post(
        f"/api/shops/{shop['id']}/experiments",
        json={
            "strategy_id": strategy["id"],
            "diagnosis_id": strategy["diagnosis_id"],
            "name": "手工复盘",
            "hypothesis": "核心指标改善。",
            "method": "before_after",
            "target_sku": strategy["sku_code"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-07",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "停止条件。",
        },
    ).json()
    result = client.post(
        f"/api/experiments/{experiment['id']}/results/manual",
        json={
            "baseline_core_metric": 100,
            "treatment_core_metric": 130,
            "baseline_guardrail_metric": 0.02,
            "treatment_guardrail_metric": 0.05,
            "baseline_orders": 30,
            "treatment_orders": 35,
            "baseline_contribution_profit": 100,
            "treatment_contribution_profit": 130,
        },
    )
    assert result.status_code == 200
    assert result.json()["result"]["recommendation"] == "adjust"


def test_tenant_isolation_and_cross_shop_strategy(client, sample_files):
    shop_a = analyzed_shop(client, sample_files)
    headers_b = {"X-Tenant-ID": "tenant-b"}
    assert client.get(f"/api/shops/{shop_a['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/api/shops/{shop_a['id']}/dashboard", headers=headers_b).status_code == 404

    shop_b = create_shop(client)
    strategy_a = next(item for item in client.get(f"/api/shops/{shop_a['id']}/strategies").json() if not item["is_disabled"])
    response = client.post(
        f"/api/shops/{shop_b['id']}/experiments",
        json={
            "strategy_id": strategy_a["id"],
            "name": "跨店铺策略",
            "hypothesis": "不应允许。",
            "method": "before_after",
            "target_sku": strategy_a["sku_code"],
            "start_date": "2026-07-01",
            "end_date": "2026-07-07",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "停止条件。",
        },
    )
    assert response.status_code == 404


def test_delete_shop_data_removes_uploaded_files(client, sample_files):
    shop = create_shop(client)
    upload = upload_sample_files(client, shop["id"], sample_files)
    upload_path = Path("storage/uploads") / shop["id"] / upload["upload_id"]
    assert upload_path.exists()
    response = client.delete(f"/api/shops/{shop['id']}/data")
    assert response.status_code == 200
    assert response.json()["deleted_files"] >= 3
    assert not upload_path.exists()


def test_html_report_escapes_sku_names(client, sample_files, tmp_path: Path):
    ops = pd.read_csv(sample_files["sku_operations"])
    ops.loc[ops["sku_code"] == "PAPER-T001", "sku_name"] = '<script>alert("x")</script>'
    files = dict(sample_files)
    files["sku_operations"] = tmp_path / "ops_xss.csv"
    ops.to_csv(files["sku_operations"], index=False)
    shop = analyzed_shop(client, files)
    report = client.get(f"/api/shops/{shop['id']}/report?format=html")
    assert report.status_code == 200
    assert '<script>alert("x")</script>' not in report.text
    assert "&lt;script&gt;" in report.text
