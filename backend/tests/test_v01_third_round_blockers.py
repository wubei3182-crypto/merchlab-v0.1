from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from app import models
from app.database import SessionLocal
from app.services.cost_resolver import CostResolver
from app.services.experiment import ExperimentService
from conftest import analyzed_shop, create_shop


def _upload_files(client, shop_id: str, ops_path: Path, costs_path: Path, refunds_path: Path | None = None):
    files = {
        "sku_operations": ("ops.csv", ops_path.open("rb"), "text/csv"),
        "sku_costs": ("costs.csv", costs_path.open("rb"), "text/csv"),
    }
    if refunds_path:
        files["refunds_reviews"] = ("refunds.csv", refunds_path.open("rb"), "text/csv")
    try:
        return client.post(f"/api/shops/{shop_id}/uploads", files=files)
    finally:
        for _, handle, _ in files.values():
            handle.close()


def _create_experiment(client, shop_id: str, target_sku: str, control_sku: str | None = None, core_metric: str = "贡献利润", guardrail_metric: str = "退款损失率"):
    return client.post(
        f"/api/shops/{shop_id}/experiments",
        json={
            "name": "第三轮实验",
            "hypothesis": "验证策略效果。",
            "method": "control_sku" if control_sku else "before_after",
            "target_sku": target_sku,
            "control_sku": control_sku,
            "start_date": "2026-07-01",
            "end_date": "2026-07-14",
            "core_metric": core_metric,
            "guardrail_metric": guardrail_metric,
            "stop_condition": "指标恶化即停止。",
        },
    )


def _experiment_ops(rows: list[dict], path: Path) -> Path:
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def test_missing_cost_sku_profit_is_null_and_excluded_from_store_profit(client, sample_files, tmp_path: Path):
    costs = pd.read_csv(sample_files["sku_costs"])
    costs = costs[costs["sku_code"] != "PAPER-T001"]
    cost_path = tmp_path / "costs_missing.csv"
    costs.to_csv(cost_path, index=False)
    shop = analyzed_shop(client, {**sample_files, "sku_costs": cost_path})

    sku = client.get(f"/api/shops/{shop['id']}/skus/PAPER-T001").json()["sku"]
    dashboard = client.get(f"/api/shops/{shop['id']}/dashboard").json()
    skus = client.get(f"/api/shops/{shop['id']}/skus?sort_by=contribution_profit&order=desc").json()
    calculated_total = sum(item["contribution_profit"] for item in skus if item["contribution_profit"] is not None)

    assert sku["profit_status"] == "cost_missing"
    assert sku["contribution_profit"] is None
    assert sku["contribution_margin"] is None
    assert skus[0]["sku_code"] != "PAPER-T001"
    assert dashboard["kpis"]["contribution_profit"] == pytest.approx(calculated_total, abs=0.01)


def test_batch_cost_uses_moving_weighted_average_after_first_batch_sold_out():
    ops = pd.DataFrame({
        "stat_date": ["2026-06-10", "2026-06-20"],
        "sku_code": ["B", "B"],
        "units_sold": [100, 1],
    })
    costs = pd.DataFrame({
        "sku_code": ["B", "B"],
        "cost_mode": ["batch", "batch"],
        "effective_date": ["2026-06-01", "2026-06-16"],
        "batch_quantity": [100, 100],
        "unit_purchase_cost": [10, 20],
    })
    resolved = CostResolver().resolve_daily_costs(ops, costs)
    assert resolved.loc[1, "product_cost_estimated_unit"] == pytest.approx(20, abs=0.01)


def test_range_only_cost_and_missing_refund_file_allow_l1_without_inventory_or_limit_diagnoses(client, sample_files, tmp_path: Path):
    ops = pd.read_csv(sample_files["sku_operations"])[["stat_date", "sku_code", "sku_name", "units_sold", "paid_amount"]]
    costs = pd.read_csv(sample_files["sku_costs"])[["sku_code", "cost_mode", "effective_date", "cost_lower_bound", "cost_upper_bound"]]
    costs["cost_mode"] = "range"
    ops_path = tmp_path / "l1_ops.csv"
    cost_path = tmp_path / "l1_costs.csv"
    ops.to_csv(ops_path, index=False)
    costs.to_csv(cost_path, index=False)

    shop = create_shop(client)
    upload = _upload_files(client, shop["id"], ops_path, cost_path)
    assert upload.status_code == 200, upload.text
    validation = upload.json()["validation"]
    assert validation["can_start_analysis"] is True
    assert validation["completeness_level"] == "L1"

    run = client.post(f"/api/shops/{shop['id']}/analysis", json={"upload_batch_id": upload.json()["upload_id"]})
    assert run.status_code == 200, run.text
    diagnoses = client.get(f"/api/shops/{shop['id']}/diagnoses").json()
    assert not {item["rule_id"] for item in diagnoses} & {"R007", "R008", "R009"}


def test_standard_experiment_csv_reuses_profit_calculation(client, sample_files, tmp_path: Path):
    shop = analyzed_shop(client, sample_files)
    experiment = _create_experiment(client, shop["id"], "PAPER-T001").json()
    rows = [
        {"stat_date": "2026-07-01", "sku_code": "PAPER-T001", "sku_name": "纸巾", "units_sold": 30, "paid_amount": 1500, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 600, "paid_buyers": 30, "visitors": 300, "order_count": 30},
        {"stat_date": "2026-07-08", "sku_code": "PAPER-T001", "sku_name": "纸巾", "units_sold": 30, "paid_amount": 1800, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 800, "paid_buyers": 35, "visitors": 300, "order_count": 35},
    ]
    baseline = _experiment_ops([rows[0]], tmp_path / "baseline.csv")
    treatment = _experiment_ops([rows[1]], tmp_path / "treatment.csv")
    for phase, path in (("baseline", baseline), ("treatment", treatment)):
        with path.open("rb") as handle:
            response = client.post(f"/api/experiments/{experiment['id']}/data?phase={phase}&group=target", files={"file": (path.name, handle, "text/csv")})
        assert response.status_code == 200, response.text

    result = client.post(f"/api/experiments/{experiment['id']}/analyze")
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["sample_size"] == 65
    assert payload["contribution_profit_change"] != 0


def test_control_sku_negative_net_effect_cannot_expand(client, sample_files, tmp_path: Path):
    shop = analyzed_shop(client, sample_files)
    experiment = _create_experiment(client, shop["id"], "PAPER-T001", control_sku="PAPER-T007").json()
    uploads = [
        ("baseline", "target", {"stat_date": "2026-07-01", "sku_code": "PAPER-T001", "sku_name": "纸巾", "units_sold": 30, "paid_amount": 1500, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 600, "paid_buyers": 30, "visitors": 300, "order_count": 30}),
        ("treatment", "target", {"stat_date": "2026-07-08", "sku_code": "PAPER-T001", "sku_name": "纸巾", "units_sold": 30, "paid_amount": 1575, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 620, "paid_buyers": 31, "visitors": 300, "order_count": 30}),
        ("baseline", "control", {"stat_date": "2026-07-01", "sku_code": "PAPER-T007", "sku_name": "对照", "units_sold": 30, "paid_amount": 1500, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 600, "paid_buyers": 30, "visitors": 300, "order_count": 30}),
        ("treatment", "control", {"stat_date": "2026-07-08", "sku_code": "PAPER-T007", "sku_name": "对照", "units_sold": 30, "paid_amount": 2000, "platform_subsidy_amount": 0, "refund_amount": 0, "ad_spend": 50, "ad_attributed_sales": 800, "paid_buyers": 35, "visitors": 300, "order_count": 30}),
    ]
    for index, (phase, group, row) in enumerate(uploads):
        path = _experiment_ops([row], tmp_path / f"exp_{index}.csv")
        with path.open("rb") as handle:
            assert client.post(f"/api/experiments/{experiment['id']}/data?phase={phase}&group={group}", files={"file": (path.name, handle, "text/csv")}).status_code == 200

    result = client.post(f"/api/experiments/{experiment['id']}/analyze").json()
    assert result["net_effect"] < 0
    assert result["recommendation"] in {"adjust", "stop"}


def test_metric_direction_and_sample_size_for_manual_results(client, sample_files):
    shop = analyzed_shop(client, sample_files)
    roas_guard = _create_experiment(client, shop["id"], "PAPER-T001", core_metric="贡献利润", guardrail_metric="推广ROAS").json()
    response = client.post(
        f"/api/experiments/{roas_guard['id']}/results/manual",
        json={"baseline_core_metric": 100, "treatment_core_metric": 130, "baseline_guardrail_metric": 1.0, "treatment_guardrail_metric": 2.0, "baseline_orders": 21, "treatment_orders": 22, "baseline_contribution_profit": 100, "treatment_contribution_profit": 130},
    )
    assert response.json()["result"]["recommendation"] == "expand"
    assert client.get(f"/api/experiments/{roas_guard['id']}/result").json()["sample_size"] == 43

    refund_core = _create_experiment(client, shop["id"], "PAPER-T001", core_metric="退款损失率", guardrail_metric="推广ROAS").json()
    response = client.post(
        f"/api/experiments/{refund_core['id']}/results/manual",
        json={"baseline_core_metric": 0.10, "treatment_core_metric": 0.05, "baseline_guardrail_metric": 1.0, "treatment_guardrail_metric": 1.0, "baseline_orders": 25, "treatment_orders": 25, "baseline_contribution_profit": 100, "treatment_contribution_profit": 110},
    )
    assert response.json()["result"]["recommendation"] == "expand"


def test_refund_loss_rate_uses_paid_plus_platform_subsidy_denominator(client, sample_files, tmp_path: Path):
    ops = pd.DataFrame([{
        "stat_date": "2026-07-01",
        "sku_code": "SUBSIDY-1",
        "sku_name": "补贴商品",
        "units_sold": 10,
        "paid_amount": 100,
        "platform_subsidy_amount": 100,
        "refund_amount": 20,
        "ad_spend": 0,
        "ad_attributed_sales": 0,
        "current_inventory": 100,
        "visitors": 100,
        "paid_buyers": 10,
        "order_count": 10,
        "impressions": 1000,
        "clicks": 100,
    }])
    costs = pd.DataFrame([{
        "sku_code": "SUBSIDY-1",
        "cost_mode": "fixed",
        "effective_date": "2026-07-01",
        "unit_purchase_cost": 5,
        "packaging_cost_per_unit": 0,
        "shipping_cost_per_unit": 0,
        "platform_fee_rate": 0,
        "lead_time_days": 3,
        "min_allowed_price": 1,
    }])
    ops_path = tmp_path / "ops.csv"
    cost_path = tmp_path / "costs.csv"
    ops.to_csv(ops_path, index=False)
    costs.to_csv(cost_path, index=False)
    shop = create_shop(client)
    upload = _upload_files(client, shop["id"], ops_path, cost_path)
    assert upload.json()["validation"]["can_start_analysis"] is True
    run = client.post(f"/api/shops/{shop['id']}/analysis", json={"upload_batch_id": upload.json()["upload_id"]})
    assert run.status_code == 200, run.text
    sku = client.get(f"/api/shops/{shop['id']}/skus/SUBSIDY-1").json()["sku"]
    assert sku["refund_loss_rate"] == pytest.approx(0.10, abs=0.01)


def test_control_experiment_uses_target_sample_size_not_treatment_profit(client):
    db = SessionLocal()
    experiment = models.Experiment(
        shop_id="sample-shop",
        tenant_id="local-dev",
        name="样本量下标实验",
        hypothesis="验证样本量下标。",
        method="control_sku",
        target_sku="TARGET",
        control_sku="CONTROL",
        start_date="2026-07-01",
        end_date="2026-07-08",
        core_metric="转化率",
        guardrail_metric="退款损失率",
        stop_condition="样本不足停止。",
    )
    frame = pd.DataFrame([
        {"phase": "baseline", "group": "target", "sku_code": "TARGET", "order_count": 50, "paid_buyers": 50, "visitors": 100, "paid_amount": 1000, "refund_amount": 0, "contribution_profit": 0},
        {"phase": "treatment", "group": "target", "sku_code": "TARGET", "order_count": 50, "paid_buyers": 60, "visitors": 100, "paid_amount": 1000, "refund_amount": 0, "contribution_profit": 5},
        {"phase": "baseline", "group": "control", "sku_code": "CONTROL", "order_count": 50, "paid_buyers": 50, "visitors": 100, "paid_amount": 1000, "refund_amount": 0, "contribution_profit": 0},
        {"phase": "treatment", "group": "control", "sku_code": "CONTROL", "order_count": 50, "paid_buyers": 50, "visitors": 100, "paid_amount": 1000, "refund_amount": 0, "contribution_profit": 0},
    ])
    try:
        result = ExperimentService()._analyze_frame(db, experiment, frame)
    finally:
        db.close()

    assert result["sample_size"] == 100
    assert result["recommendation"] != "inconclusive"


def test_control_experiment_small_sample_stays_inconclusive_even_with_large_profit(client):
    db = SessionLocal()
    experiment = models.Experiment(
        shop_id="sample-shop",
        tenant_id="local-dev",
        name="小样本实验",
        hypothesis="验证样本不足。",
        method="control_sku",
        target_sku="TARGET",
        control_sku="CONTROL",
        start_date="2026-07-01",
        end_date="2026-07-08",
        core_metric="转化率",
        guardrail_metric="退款损失率",
        stop_condition="样本不足停止。",
    )
    frame = pd.DataFrame([
        {"phase": "baseline", "group": "target", "sku_code": "TARGET", "order_count": 1, "paid_buyers": 1, "visitors": 10, "paid_amount": 100, "refund_amount": 0, "contribution_profit": 0},
        {"phase": "treatment", "group": "target", "sku_code": "TARGET", "order_count": 1, "paid_buyers": 5, "visitors": 10, "paid_amount": 100, "refund_amount": 0, "contribution_profit": 1000},
        {"phase": "baseline", "group": "control", "sku_code": "CONTROL", "order_count": 1, "paid_buyers": 1, "visitors": 10, "paid_amount": 100, "refund_amount": 0, "contribution_profit": 0},
        {"phase": "treatment", "group": "control", "sku_code": "CONTROL", "order_count": 1, "paid_buyers": 1, "visitors": 10, "paid_amount": 100, "refund_amount": 0, "contribution_profit": 0},
    ])
    try:
        result = ExperimentService()._analyze_frame(db, experiment, frame)
    finally:
        db.close()

    assert result["sample_size"] == 2
    assert result["recommendation"] == "inconclusive"


def test_l1_range_only_dashboard_and_sku_show_gross_profit(client, tmp_path: Path):
    ops = pd.DataFrame([{
        "stat_date": "2026-07-01",
        "sku_code": "L1-SKU",
        "sku_name": "L1基础商品",
        "units_sold": 10,
        "paid_amount": 100,
    }])
    costs = pd.DataFrame([{
        "sku_code": "L1-SKU",
        "cost_mode": "range",
        "effective_date": "2026-07-01",
        "cost_lower_bound": 4,
        "cost_upper_bound": 6,
    }])
    ops_path = tmp_path / "l1_ops.csv"
    cost_path = tmp_path / "l1_costs.csv"
    ops.to_csv(ops_path, index=False)
    costs.to_csv(cost_path, index=False)
    shop = create_shop(client)
    upload = _upload_files(client, shop["id"], ops_path, cost_path)
    assert upload.status_code == 200, upload.text

    run = client.post(f"/api/shops/{shop['id']}/analysis", json={"upload_batch_id": upload.json()["upload_id"]})
    assert run.status_code == 200, run.text
    dashboard = client.get(f"/api/shops/{shop['id']}/dashboard").json()
    sku = client.get(f"/api/shops/{shop['id']}/skus/L1-SKU").json()["sku"]

    assert dashboard["completeness_level"] == "L1"
    assert dashboard["profit_metric_mode"] == "gross_profit"
    assert dashboard["kpis"]["gross_profit"] == pytest.approx(50, abs=0.01)
    assert dashboard["kpis"]["gross_margin"] == pytest.approx(0.5, abs=0.01)
    assert dashboard["kpis"]["contribution_profit"] is None
    assert sku["gross_profit"] == pytest.approx(50, abs=0.01)
    assert sku["gross_margin"] == pytest.approx(0.5, abs=0.01)
    assert sku["unit_gross_profit"] == pytest.approx(5, abs=0.01)
    assert sku["profit_status"] == "basic_profit_only"
    assert sku["sku_segment"] != "成本缺失"


def _insert_versioned_experiment_fixture(target_sku: str, second_unit_cost: float, include_target_cost: bool = True):
    db = SessionLocal()
    shop = models.Shop(name="版本绑定店铺", platform="pinduoduo", category="测试", tenant_id="local-dev")
    db.add(shop)
    db.flush()
    run1 = models.AnalysisRun(shop_id=shop.id, tenant_id=shop.tenant_id, upload_batch_id="batch-one", status="succeeded")
    run2 = models.AnalysisRun(shop_id=shop.id, tenant_id=shop.tenant_id, upload_batch_id="batch-two", status="succeeded")
    db.add_all([run1, run2])
    db.flush()
    for upload_batch_id, unit_cost in (("batch-one", 1), ("batch-two", second_unit_cost)):
        sku_for_cost = target_sku if upload_batch_id == "batch-one" or include_target_cost else "OTHER-SKU"
        db.add(models.SkuCost(
            shop_id=shop.id,
            tenant_id=shop.tenant_id,
            upload_batch_id=upload_batch_id,
            sku_code=sku_for_cost,
            effective_date=pd.to_datetime("2026-07-01").date(),
            raw={
                "sku_code": sku_for_cost,
                "cost_mode": "fixed",
                "effective_date": "2026-07-01",
                "unit_purchase_cost": unit_cost,
                "packaging_cost_per_unit": 0,
                "shipping_cost_per_unit": 0,
                "platform_fee_rate": 0,
            },
        ))
    db.add(models.SkuAnalysisResult(
        shop_id=shop.id,
        tenant_id=shop.tenant_id,
        analysis_run_id=run2.id,
        sku_code=target_sku,
        sku_name="实验商品",
        net_sales_revenue=100,
        gross_profit=100 if include_target_cost else None,
        gross_margin=0.5 if include_target_cost else None,
        unit_gross_profit=5 if include_target_cost else None,
        contribution_profit=100 if include_target_cost else None,
        contribution_margin=0.5 if include_target_cost else None,
        unit_contribution_profit=5 if include_target_cost else None,
        ad_roas=0,
        refund_loss_rate=0,
        inventory_days=0,
        sku_segment="测试",
        risk_type="测试",
        cost_confidence="high" if include_target_cost else "missing",
        profit_status="calculated" if include_target_cost else "cost_missing",
        raw={},
    ))
    strategy = models.StrategyCandidate(
        shop_id=shop.id,
        tenant_id=shop.tenant_id,
        analysis_run_id=run2.id,
        sku_code=target_sku,
        strategy_code="TEST-STRATEGY",
        action_type="operation",
        issue_type="测试问题",
        strategy_name="测试策略",
        priority_score=80,
        expected_impact=60,
        data_confidence=90,
        feasibility=90,
        speed=80,
        risk_penalty=0,
        constraint_fit=100,
        is_disabled=False,
        reason="测试",
        recommended_action="测试",
        recommended_experiment_method="before_after",
        raw={},
    )
    db.add(strategy)
    db.commit()
    payload = {"shop_id": shop.id, "strategy_id": strategy.id, "run2_id": run2.id, "upload_batch_id": run2.upload_batch_id}
    db.close()
    return payload


def test_experiment_profit_uses_strategy_analysis_upload_batch_only(client, tmp_path: Path):
    fixture = _insert_versioned_experiment_fixture("EXP-SKU", second_unit_cost=20, include_target_cost=True)
    response = client.post(
        f"/api/shops/{fixture['shop_id']}/experiments",
        json={
            "strategy_id": fixture["strategy_id"],
            "name": "版本绑定实验",
            "hypothesis": "只使用第二批成本。",
            "method": "before_after",
            "target_sku": "EXP-SKU",
            "start_date": "2026-07-01",
            "end_date": "2026-07-08",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "样本不足停止。",
        },
    )
    assert response.status_code == 200, response.text
    experiment = response.json()
    assert experiment["analysis_run_id"] == fixture["run2_id"]
    assert experiment["upload_batch_id"] == fixture["upload_batch_id"]

    rows = [
        {"stat_date": "2026-07-01", "sku_code": "EXP-SKU", "sku_name": "实验商品", "units_sold": 20, "paid_amount": 1000, "refund_amount": 0, "ad_spend": 0, "order_count": 20},
        {"stat_date": "2026-07-08", "sku_code": "EXP-SKU", "sku_name": "实验商品", "units_sold": 80, "paid_amount": 4000, "refund_amount": 0, "ad_spend": 0, "order_count": 80},
    ]
    for phase, row in (("baseline", rows[0]), ("treatment", rows[1])):
        path = _experiment_ops([row], tmp_path / f"{phase}.csv")
        with path.open("rb") as handle:
            assert client.post(f"/api/experiments/{experiment['id']}/data?phase={phase}&group=target", files={"file": (path.name, handle, "text/csv")}).status_code == 200

    result = client.post(f"/api/experiments/{experiment['id']}/analyze").json()
    assert result["sample_size"] == 100
    assert result["contribution_profit_change"] == pytest.approx(1800, abs=0.01)
    assert result["recommendation"] != "inconclusive"


def test_profit_experiment_missing_cost_is_inconclusive(client, tmp_path: Path):
    fixture = _insert_versioned_experiment_fixture("MISS-SKU", second_unit_cost=20, include_target_cost=False)
    response = client.post(
        f"/api/shops/{fixture['shop_id']}/experiments",
        json={
            "strategy_id": fixture["strategy_id"],
            "name": "缺成本实验",
            "hypothesis": "缺成本不能计算利润实验。",
            "method": "before_after",
            "target_sku": "MISS-SKU",
            "start_date": "2026-07-01",
            "end_date": "2026-07-08",
            "core_metric": "贡献利润",
            "guardrail_metric": "退款损失率",
            "stop_condition": "样本不足停止。",
        },
    )
    assert response.status_code == 200, response.text
    experiment = response.json()
    rows = [
        {"stat_date": "2026-07-01", "sku_code": "MISS-SKU", "sku_name": "缺成本商品", "units_sold": 20, "paid_amount": 1000, "refund_amount": 0, "ad_spend": 0, "order_count": 20},
        {"stat_date": "2026-07-08", "sku_code": "MISS-SKU", "sku_name": "缺成本商品", "units_sold": 80, "paid_amount": 4000, "refund_amount": 0, "ad_spend": 0, "order_count": 80},
    ]
    for phase, row in (("baseline", rows[0]), ("treatment", rows[1])):
        path = _experiment_ops([row], tmp_path / f"missing_{phase}.csv")
        with path.open("rb") as handle:
            assert client.post(f"/api/experiments/{experiment['id']}/data?phase={phase}&group=target", files={"file": (path.name, handle, "text/csv")}).status_code == 200

    result = client.post(f"/api/experiments/{experiment['id']}/analyze").json()
    assert result["recommendation"] == "inconclusive"
    assert result["data_sufficiency"] == "insufficient"
    assert "缺少有效成本" in result["uncertainty"]
