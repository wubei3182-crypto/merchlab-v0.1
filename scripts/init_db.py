from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.database import init_db  # noqa: E402


def reset_local_sqlite() -> None:
    settings = get_settings()
    database_url = settings.database_url
    if not database_url.startswith("sqlite:///") or database_url == "sqlite:///:memory:":
        return
    raw_path = unquote(database_url.removeprefix("sqlite:///"))
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = (ROOT / db_path).resolve()
    root = ROOT.resolve()
    if root not in db_path.parents and db_path != root:
        raise RuntimeError(f"Refusing to remove SQLite file outside project: {db_path}")
    if db_path.exists():
        db_path.unlink()


if __name__ == "__main__":
    reset_local_sqlite()
    init_db()
    print("MerchLab database initialized.")
