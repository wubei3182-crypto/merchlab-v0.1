from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    env = os.environ.copy()
    env.setdefault("NEXT_PUBLIC_API_BASE", "http://localhost:8000")
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--reload", "--port", "8000"],
        cwd=ROOT,
        env=env,
    )
    frontend = subprocess.Popen(["npm", "run", "dev"], cwd=ROOT / "frontend", env=env)
    processes = [backend, frontend]

    def stop(_signum=None, _frame=None):
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        while True:
            for process in processes:
                code = process.poll()
                if code is not None:
                    stop()
                    return code
            signal.pause()
    finally:
        stop()


if __name__ == "__main__":
    raise SystemExit(main())
