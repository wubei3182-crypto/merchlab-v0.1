from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class WindowComparison:
    previous_start: pd.Timestamp
    previous_end: pd.Timestamp
    current_start: pd.Timestamp
    current_end: pd.Timestamp
    previous_frame: pd.DataFrame
    current_frame: pd.DataFrame

    @property
    def label(self) -> str:
        return f"{self.current_start.date()}至{self.current_end.date()}"


class RollingWindowScanner:
    def scan(
        self,
        frame: pd.DataFrame,
        sku_code: str,
        window_days: int,
        minimum_rows: int,
    ) -> list[WindowComparison]:
        if frame.empty:
            return []
        data = frame[frame["sku_code"].astype(str) == str(sku_code)].copy()
        if data.empty:
            return []
        data["stat_date"] = pd.to_datetime(data["stat_date"], errors="coerce")
        data = data.dropna(subset=["stat_date"]).sort_values("stat_date")
        if data.empty:
            return []

        start = data["stat_date"].min().normalize()
        end = data["stat_date"].max().normalize()
        comparisons: list[WindowComparison] = []
        current_start = start + pd.Timedelta(days=window_days)
        while current_start + pd.Timedelta(days=window_days - 1) <= end:
            current_end = current_start + pd.Timedelta(days=window_days - 1)
            previous_start = current_start - pd.Timedelta(days=window_days)
            previous_end = current_start - pd.Timedelta(days=1)
            previous = data[(data["stat_date"] >= previous_start) & (data["stat_date"] <= previous_end)]
            current = data[(data["stat_date"] >= current_start) & (data["stat_date"] <= current_end)]
            if previous["stat_date"].nunique() >= minimum_rows and current["stat_date"].nunique() >= minimum_rows:
                comparisons.append(
                    WindowComparison(
                        previous_start=previous_start,
                        previous_end=previous_end,
                        current_start=current_start,
                        current_end=current_end,
                        previous_frame=previous,
                        current_frame=current,
                    )
                )
            current_start += pd.Timedelta(days=1)
        return comparisons
