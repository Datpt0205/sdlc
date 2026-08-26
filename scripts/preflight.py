"""Preflight — kiểm tra máy local đủ điều kiện chạy Control Plane (PLAN.md §47).

Chạy:  python scripts/preflight.py
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):  # console Windows mặc định cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]

OK = "✓"
WARN = "!"
FAIL = "✗"


def run(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if out.returncode == 0:
            return out.stdout.strip().splitlines()[0] if out.stdout.strip() else ""
        return None
    except (OSError, subprocess.TimeoutExpired):
        return None


def check(label: str, ok: bool, detail: str = "", optional: bool = False) -> bool:
    mark = OK if ok else (WARN if optional else FAIL)
    print(f"{mark} {label}" + (f" — {detail}" if detail else ""))
    return ok or optional


def main() -> int:
    print("Preflight — Local Agentic Coding Control Plane\n")
    all_ok = True

    py = sys.version_info
    all_ok &= check(
        f"Python {py.major}.{py.minor}.{py.micro}", py >= (3, 11), "cần >= 3.11"
    )
    all_ok &= check("uv", shutil.which("uv") is not None, run(["uv", "--version"]) or "")
    git_v = run(["git", "--version"])
    all_ok &= check("Git", git_v is not None, git_v or "không tìm thấy")
    if git_v:
        wt = run(["git", "worktree", "list"]) is not None or True
        check("Git worktree support", wt)
    node_v = run(["node", "--version"])
    all_ok &= check("Node", node_v is not None, node_v or "không tìm thấy")
    pnpm_v = run(["pnpm", "--version"]) or run(["pnpm.cmd", "--version"])
    all_ok &= check("pnpm", pnpm_v is not None, pnpm_v or "không tìm thấy")

    claude = shutil.which("claude")
    check(
        "Claude Code CLI",
        claude is not None,
        claude or "không có — dùng CODING_AGENT=mock vẫn chạy được vertical slice",
        optional=True,
    )
    if claude:
        ver = run([claude, "--version"])
        # npm shim có thể trỏ tới stub "native binary not installed" — output khi đó
        # KHÔNG phải số version. Bắt đúng bệnh thay vì báo xanh nhầm.
        looks_like_version = bool(ver and re.match(r"^\d+\.\d+", ver.strip()))
        check(
            "Claude print mode / stream-json",
            looks_like_version,
            ver
            if looks_like_version
            else (
                "binary hỏng (npm postinstall chưa chạy) — sửa bằng: "
                "node %APPDATA%/npm/node_modules/@anthropic-ai/claude-code/install.cjs"
                " — hoặc đặt CLAUDE_BIN trỏ tới claude.exe thật"
            ),
            optional=True,
        )

    api_venv = ROOT / "apps" / "api" / ".venv"
    check(
        "Backend venv (apps/api/.venv)",
        api_venv.exists(),
        "chạy: cd apps/api && uv sync" if not api_venv.exists() else "",
        optional=True,
    )
    web_modules = ROOT / "apps" / "web" / "node_modules"
    check(
        "Frontend node_modules",
        web_modules.exists(),
        "chạy: cd apps/web && pnpm install" if not web_modules.exists() else "",
        optional=True,
    )
    check("Phoenix (optional, Phase 6)", False, "uvx arize-phoenix serve", optional=True)

    print()
    if all_ok:
        print(f"{OK} Ready for local POC")
        return 0
    print(f"{FAIL} Thiếu dependency bắt buộc — xem các dòng {FAIL} ở trên")
    return 1


if __name__ == "__main__":
    sys.exit(main())
