from __future__ import annotations


LIMIT_PRICE_CONVERSION_DECLINE_THRESHOLD = 0.12

STRATEGY_SCORE_WEIGHTS = {
    "expected_profit_impact": 0.30,
    "severity": 0.20,
    "data_confidence": 0.15,
    "feasibility": 0.15,
    "speed": 0.10,
    "constraint_fit": 0.10,
}

SEVERITY_SCORE = {
    "高": 90,
    "中高": 78,
    "中": 65,
    "低": 45,
}
