"""Tạo git repo demo từ fixtures/demo-python-app → .local-data/demo-repo.

Chạy:  python scripts/setup_fixture_repo.py
In ra đường dẫn repo + spec để dán vào form New Run.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # console Windows mặc định cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "fixtures" / "demo-python-app"
TARGET = ROOT / ".local-data" / "demo-repo"
SPEC = ROOT / "fixtures" / "specs" / "add-health-endpoint.md"


def _force_remove(func, path, exc_info):  # noqa: ANN001 — shutil onerror signature
    """Windows: object trong .git là read-only — gỡ cờ rồi xoá lại."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def main() -> int:
    if TARGET.exists():
        shutil.rmtree(TARGET, onerror=_force_remove)
    shutil.copytree(SOURCE, TARGET)

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-C", str(TARGET), *args], check=True, capture_output=True
        )

    git("init", "-b", "main")
    git("config", "user.name", "Fixture Bot")
    git("config", "user.email", "fixture@local")
    git("add", "-A")
    git("commit", "-m", "initial demo app")

    print("Fixture repo sẵn sàng cho New Run:")
    print(f"  Repository path : {TARGET}")
    print("  Base branch     : main")
    print(f"  Spec path       : {SPEC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
