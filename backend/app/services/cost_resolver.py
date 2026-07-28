from __future__ import annotations

import pandas as pd


NUMERIC_DEFAULTS = {
    "unit_purchase_cost": 0.0,
    "cost_lower_bound": 0.0,
    "cost_upper_bound": 0.0,
    "batch_quantity": 1.0,
    "packaging_cost_per_unit": 0.0,
    "shipping_cost_per_unit": 0.0,
    "platform_fee_rate": 0.0,
    "other_variable_cost_per_unit": 0.0,
    "confirmed_rebate_per_unit": 0.0,
    "expected_rebate_per_unit": 0.0,
    "min_allowed_price": 0.0,
    "recommended_retail_price": 0.0,
    "lead_time_days": 0.0,
}


class CostResolver:
    def resolve_daily_costs(self, operations: pd.DataFrame, costs: pd.DataFrame) -> pd.DataFrame:
        ops = operations.copy()
        ops["stat_date"] = pd.to_datetime(ops["stat_date"], errors="coerce")
        cost_frame = self._prepare_costs(costs)
        if cost_frame.empty:
            return self._mark_missing(ops)

        resolved_parts: list[pd.DataFrame] = []
        for sku_code, sku_ops in ops.sort_values("stat_date").groupby("sku_code", sort=False):
            sku_costs = cost_frame[cost_frame["sku_code"].astype(str) == str(sku_code)].sort_values("effective_date")
            if sku_costs.empty:
                resolved_parts.append(self._mark_missing(sku_ops))
                continue
            resolved_parts.append(self._resolve_sku(sku_ops.copy(), sku_costs.copy()))
        return pd.concat(resolved_parts, ignore_index=True) if resolved_parts else self._mark_missing(ops)

    def _prepare_costs(self, costs: pd.DataFrame) -> pd.DataFrame:
        frame = costs.copy()
        if frame.empty or "sku_code" not in frame.columns:
            return pd.DataFrame()
        frame["effective_date"] = pd.to_datetime(frame.get("effective_date"), errors="coerce")
        frame = frame.dropna(subset=["effective_date"])
        if "cost_mode" not in frame.columns:
            frame["cost_mode"] = "fixed"
        for column, default in NUMERIC_DEFAULTS.items():
            if column not in frame.columns:
                frame[column] = default
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        if "supplier_name" not in frame.columns:
            frame["supplier_name"] = ""
        frame["supplier_name"] = frame["supplier_name"].fillna("").astype(str)
        return frame

    def _resolve_sku(self, sku_ops: pd.DataFrame, sku_costs: pd.DataFrame) -> pd.DataFrame:
        rows = []
        for _, op in sku_ops.iterrows():
            candidates = sku_costs[sku_costs["effective_date"] <= op["stat_date"]]
            if candidates.empty:
                rows.append({**op.to_dict(), **self._missing_cost_values()})
                continue
            mode = str(candidates.iloc[-1].get("cost_mode") or "fixed").lower()
            if mode == "batch":
                cost_values = self._batch_cost(candidates)
            elif mode == "supplier":
                same_day = candidates[candidates["effective_date"] == candidates["effective_date"].max()]
                cost_values = self._supplier_cost(same_day)
            else:
                cost_values = self._single_cost(candidates.iloc[-1])
            rows.append({**op.to_dict(), **cost_values})
        return pd.DataFrame(rows)

    def _single_cost(self, row: pd.Series) -> dict:
        mode = str(row.get("cost_mode") or "fixed").lower()
        unit = self._num(row.get("unit_purchase_cost"))
        low = self._num(row.get("cost_lower_bound")) or unit
        high = self._num(row.get("cost_upper_bound")) or unit
        if mode == "range":
            estimated = unit or (low + high) / 2
            confidence = "medium"
        else:
            estimated = unit or (low + high) / 2
            low = estimated if low == 0 else low
            high = estimated if high == 0 else high
            confidence = "high"
        return self._cost_payload(row, estimated, low, high, confidence)

    def _batch_cost(self, candidates: pd.DataFrame) -> dict:
        valid = candidates[pd.to_numeric(candidates["batch_quantity"], errors="coerce").fillna(0) > 0]
        if valid.empty:
            return self._single_cost(candidates.iloc[-1])
        qty = pd.to_numeric(valid["batch_quantity"], errors="coerce").fillna(0)
        unit = pd.to_numeric(valid["unit_purchase_cost"], errors="coerce").fillna(0)
        weighted = float((qty * unit).sum() / qty.sum()) if qty.sum() else float(unit.iloc[-1])
        row = valid.iloc[-1]
        return self._cost_payload(row, weighted, weighted, weighted, "high")

    def _supplier_cost(self, rows: pd.DataFrame) -> dict:
        if len(rows) <= 1:
            return self._single_cost(rows.iloc[-1])
        units = pd.to_numeric(rows["unit_purchase_cost"], errors="coerce").dropna()
        if units.empty:
            return self._single_cost(rows.iloc[-1])
        row = rows.iloc[-1]
        return self._cost_payload(row, float(units.mean()), float(units.min()), float(units.max()), "low")

    def _cost_payload(self, row: pd.Series, estimated: float, low: float, high: float, confidence: str) -> dict:
        values = {
            "product_cost_estimated_unit": estimated,
            "product_cost_low_unit": low,
            "product_cost_high_unit": high,
            "cost_confidence": confidence,
            "cost_mode": str(row.get("cost_mode") or "fixed"),
        }
        for column in NUMERIC_DEFAULTS:
            if column in {"unit_purchase_cost", "cost_lower_bound", "cost_upper_bound", "batch_quantity"}:
                continue
            values[column] = self._num(row.get(column))
        return values

    def _mark_missing(self, frame: pd.DataFrame) -> pd.DataFrame:
        rows = frame.copy()
        for key, value in self._missing_cost_values().items():
            rows[key] = value
        return rows

    @staticmethod
    def _missing_cost_values() -> dict:
        values = {
            "product_cost_estimated_unit": 0.0,
            "product_cost_low_unit": 0.0,
            "product_cost_high_unit": 0.0,
            "cost_confidence": "missing",
            "cost_mode": "missing",
        }
        for column in NUMERIC_DEFAULTS:
            if column not in {"unit_purchase_cost", "cost_lower_bound", "cost_upper_bound", "batch_quantity"}:
                values[column] = 0.0
        return values

    @staticmethod
    def _num(value) -> float:
        try:
            if pd.isna(value):
                return 0.0
            return float(value)
        except (TypeError, ValueError):
            return 0.0
