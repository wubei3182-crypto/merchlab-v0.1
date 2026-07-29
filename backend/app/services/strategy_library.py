from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StrategyTemplate:
    strategy_code: str
    rule_id: str
    name: str
    action_type: str
    description: str
    expected_impact: float
    feasibility: float
    speed: float
    base_risk: float
    requires_price_change: bool = False
    requires_inventory: bool = False
    recommended_experiment_method: str = "before_after"


@dataclass(frozen=True)
class ConstraintResult:
    is_disabled: bool
    reason: str | None
    fit_score: float


STRATEGY_TEMPLATES: dict[str, list[StrategyTemplate]] = {
    "R001": [
        StrategyTemplate("R001-AD-TRIM", "R001", "收缩高成本推广计划", "ad_budget", "保留高转化流量，暂停贡献利润为负的计划。", 82, 86, 78, 10),
        StrategyTemplate("R001-COUPON-GUARD", "R001", "优惠力度利润护栏", "promotion", "降低商家承担优惠，并按单件贡献利润设停损线。", 78, 80, 70, 12),
        StrategyTemplate("R001-BUNDLE", "R001", "组合装提高客单利润", "bundle", "用组合装提升客单价并摊薄履约成本。", 72, 68, 58, 16, recommended_experiment_method="control_sku"),
    ],
    "R002": [
        StrategyTemplate("R002-PAUSE-ADS", "R002", "暂停低效广告止损", "ad_budget", "先停止无法覆盖完整成本的推广。", 88, 86, 86, 8),
        StrategyTemplate("R002-COST-NEGOTIATE", "R002", "采购成本谈判", "cost", "与供应商谈判采购价或返利条款。", 84, 58, 42, 12),
        StrategyTemplate("R002-FULFILLMENT", "R002", "物流和包材优化", "fulfillment", "降低单件物流、包材和其他变动成本。", 74, 70, 55, 10),
        StrategyTemplate("R002-BUNDLE-AOV", "R002", "组合装提高客单价", "bundle", "测试组合装提高客单价和单件贡献利润。", 70, 66, 52, 16, recommended_experiment_method="control_sku"),
    ],
    "R003": [
        StrategyTemplate("R003-KEYWORD-STOP", "R003", "暂停低效关键词", "ad_budget", "暂停ROAS和贡献利润双低的关键词。", 80, 84, 82, 9),
        StrategyTemplate("R003-CREATIVE-TEST", "R003", "素材小预算测试", "creative", "用小预算测试新素材，避免大额低效扩量。", 74, 78, 68, 12),
        StrategyTemplate("R003-DAYPART", "R003", "调整投放时间", "ad_budget", "把预算集中到高转化时段。", 68, 75, 72, 10),
        StrategyTemplate("R003-BUDGET-SHIFT", "R003", "预算转移至高利润SKU", "portfolio", "把预算迁移到贡献利润率更高的SKU。", 78, 70, 60, 14, recommended_experiment_method="control_sku"),
    ],
    "R004": [
        StrategyTemplate("R004-MAIN-IMAGE", "R004", "优化规格主图", "content", "在主图突出规格、尺寸和使用场景。", 72, 82, 60, 8),
        StrategyTemplate("R004-DETAIL-SIZE", "R004", "增加详情页尺寸对比", "content", "用尺寸对比和适用场景减少误购退款。", 70, 78, 55, 8),
        StrategyTemplate("R004-CS-CONFIRM", "R004", "客服下单前规格确认", "service", "对高退款SKU增加下单前规格确认话术。", 66, 72, 50, 12),
        StrategyTemplate("R004-SUPPLIER-QA", "R004", "包装或供应商治理", "quality", "排查包装破损、质量和供应商批次问题。", 76, 62, 38, 14),
    ],
    "R006": [
        StrategyTemplate("R006-COUPON-REDUCE", "R006", "降低商家优惠承担", "promotion", "减少商家券或缩短活动周期。", 82, 80, 76, 12),
        StrategyTemplate("R006-PROFIT-GUARD", "R006", "活动利润护栏", "promotion", "按单件贡献利润设置活动停损规则。", 76, 82, 70, 8),
        StrategyTemplate("R006-CROSS-SELL", "R006", "试用装关联高毛利商品", "bundle", "用关联销售补足活动SKU低利润。", 68, 66, 52, 14, recommended_experiment_method="control_sku"),
    ],
    "R007": [
        StrategyTemplate("R007-STOP-REPLENISH", "R007", "暂停补货", "inventory", "冻结补货直到库存回到合理天数。", 74, 90, 90, 4, requires_inventory=True),
        StrategyTemplate("R007-BUNDLE-CLEAR", "R007", "组合销售清库存", "bundle", "用组合销售消化库存，同时监控贡献利润。", 72, 72, 56, 14, requires_inventory=True),
        StrategyTemplate("R007-RELATED-SALE", "R007", "关联销售带动库存周转", "bundle", "与高流量SKU做关联销售。", 66, 70, 50, 12, requires_inventory=True),
        StrategyTemplate("R007-GUARDED-PROMO", "R007", "有利润护栏的清库存活动", "promotion", "清库存活动必须设置贡献利润停损线。", 70, 68, 62, 18, requires_inventory=True),
    ],
    "R008": [
        StrategyTemplate("R008-REPLENISH", "R008", "立即评估补货", "inventory", "按提前期和日销重新计算补货量。", 86, 78, 42, 10, requires_inventory=True),
        StrategyTemplate("R008-TRAFFIC-LIMIT", "R008", "限制低利润流量", "ad_budget", "到货前降低低利润流量消耗。", 76, 82, 80, 8, requires_inventory=True),
    ],
    "R009": [
        StrategyTemplate("R009-DIRECT-DISCOUNT", "R009", "直接降价测试", "price", "测试进一步降价拉动转化。", 62, 52, 78, 28, requires_price_change=True),
        StrategyTemplate("R009-CONTENT-VALUE", "R009", "主图与详情页卖点优化", "content", "在不降价的情况下强化卖点、规格和使用场景。", 70, 84, 58, 8),
        StrategyTemplate("R009-REVIEW-EDU", "R009", "材质教育与评价内容优化", "content", "用材质说明和评价内容改善限价下的信任转化。", 66, 78, 52, 8),
        StrategyTemplate("R009-BUNDLE-LINK", "R009", "组合装或关联销售", "bundle", "通过组合装或关联销售提高有效客单。", 68, 66, 48, 14, recommended_experiment_method="control_sku"),
    ],
}


class StrategyConstraintService:
    def evaluate(self, strategy: StrategyTemplate, sku_context: dict) -> ConstraintResult:
        min_price = float(sku_context.get("min_allowed_price") or 0)
        avg_price = float(sku_context.get("avg_selling_price") or 0)
        inventory_days = float(sku_context.get("inventory_days") or 0)

        if strategy.requires_price_change and min_price > 0 and avg_price <= min_price * 1.04:
            return ConstraintResult(True, f"当前成交价已接近最低允许售价 {min_price:.2f} 元，不能创建继续降价实验。", 20)
        if strategy.requires_inventory and inventory_days <= 0:
            return ConstraintResult(True, "缺少有效库存数据，暂不能执行库存类策略。", 45)
        return ConstraintResult(False, None, 90 if not strategy.requires_price_change else 72)
