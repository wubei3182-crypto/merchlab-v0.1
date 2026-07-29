from __future__ import annotations

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database import SessionLocal, init_db  # noqa: E402
from app.services.demo import DemoService  # noqa: E402


def main() -> int:
    init_db()
    with SessionLocal() as db:
        result = DemoService().cleanup_expired_demo_data(db)
    print(
        "Demo cleanup finished: "
        f"{result['deleted_shops']} shops, "
        f"{result['deleted_records']} records, "
        f"{result['deleted_files']} files deleted."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
