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
                cost_values = self._batch_cost_for_date(sku_ops, sku_costs, op["stat_date"])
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
        range_low = self._num(row.get("cost_lower_bound"))
        range_high = self._num(row.get("cost_upper_bound"))
        has_unit = unit > 0
        has_range = range_low > 0 and range_high > 0
        if not has_unit and not has_range:
            return self._missing_cost_values()
        low = range_low if has_range else unit
        high = range_high if has_range else unit
        if mode == "range":
            estimated = unit if has_unit else (low + high) / 2
            confidence = "medium"
        else:
            estimated = unit if has_unit else (low + high) / 2
            low = estimated if low == 0 else low
            high = estimated if high == 0 else high
            confidence = "high"
        return self._cost_payload(row, estimated, low, high, confidence)

    def _batch_cost_for_date(self, sku_ops: pd.DataFrame, sku_costs: pd.DataFrame, stat_date: pd.Timestamp) -> dict:
        batches = sku_costs[sku_costs["cost_mode"].astype(str).str.lower() == "batch"].sort_values("effective_date")
        batches = batches[pd.to_numeric(batches["batch_quantity"], errors="coerce").fillna(0) > 0]
        if batches.empty:
            candidates = sku_costs[sku_costs["effective_date"] <= stat_date]
            return self._single_cost(candidates.iloc[-1]) if not candidates.empty else self._missing_cost_values()

        ops = sku_ops.sort_values("stat_date").copy()
        batch_index = 0
        stock_qty = 0.0
        stock_cost = 0.0
        current_unit_cost: float | None = None
        last_row = batches.iloc[0]

        for _, op in ops.iterrows():
            op_date = op["stat_date"]
            while batch_index < len(batches) and batches.iloc[batch_index]["effective_date"] <= op_date:
                batch = batches.iloc[batch_index]
                qty = self._num(batch.get("batch_quantity"))
                unit = self._num(batch.get("unit_purchase_cost"))
                if qty > 0 and unit > 0:
                    stock_cost += qty * unit
                    stock_qty += qty
                    current_unit_cost = stock_cost / stock_qty if stock_qty else unit
                    last_row = batch
                batch_index += 1

            if pd.Timestamp(op_date) == pd.Timestamp(stat_date):
                if current_unit_cost is None:
                    return self._missing_cost_values()
                return self._cost_payload(last_row, current_unit_cost, current_unit_cost, current_unit_cost, "high")

            units_sold = max(self._num(op.get("units_sold")), 0.0)
            if current_unit_cost is not None and units_sold > 0:
                issue_qty = min(units_sold, stock_qty)
                stock_qty -= issue_qty
                stock_cost -= issue_qty * current_unit_cost
                if stock_qty <= 1e-9:
                    stock_qty = 0.0
                    stock_cost = 0.0
                current_unit_cost = stock_cost / stock_qty if stock_qty > 0 else current_unit_cost

        return self._missing_cost_values()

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
            "profit_status": "calculated",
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
            "product_cost_estimated_unit": pd.NA,
            "product_cost_low_unit": pd.NA,
            "product_cost_high_unit": pd.NA,
            "cost_confidence": "missing",
            "cost_mode": "missing",
            "profit_status": "cost_missing",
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
