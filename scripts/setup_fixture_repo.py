"""Tạo git repo demo từ fixtures/demo-python-app → .local-data/demo-repo.

Chạy:  python scripts/setup_fixture_repo.py
In ra đường dẫn repo + spec để dán vào form New Run.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "fixtures" / "demo-python-app"
TARGET = ROOT / ".local-data" / "demo-repo"
SPEC = ROOT / "fixtures" / "specs" / "add-health-endpoint.md"


def main() -> int:
    if TARGET.exists():
        shutil.rmtree(TARGET)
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
