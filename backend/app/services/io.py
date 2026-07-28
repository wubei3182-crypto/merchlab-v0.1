from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd


class CsvReadError(ValueError):
    def __init__(self, filename: str, message: str):
        super().__init__(message)
        self.filename = filename
        self.message = message


def read_csv_flexible(path: Path) -> pd.DataFrame:
    errors: list[str] = []
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return pd.read_csv(path, encoding=encoding, index_col=False)
        except UnicodeDecodeError as exc:
            errors.append(f"{encoding}: {exc}")
        except pd.errors.EmptyDataError as exc:
            raise CsvReadError(path.name, "文件为空，无法读取CSV。") from exc
    raise CsvReadError(path.name, "CSV编码错误，请使用UTF-8或GB18030编码。")


def records_from_dataframe(df: pd.DataFrame) -> list[dict]:
    normalized = df.where(pd.notna(df), None)
    return normalized.to_dict(orient="records")


def ensure_columns(df: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    for column in columns:
        if column not in df.columns:
            df[column] = 0
    return df
