"""PlaywrightBrowserVerifier — BrowserVerifierPort (P14).

Ưu tiên deterministic Playwright test/CLI thay vì MCP (PLAN §12.3).
Chỉ chạy khi worktree thật sự có Playwright setup; không có → skip.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from agentic_platform.application.dto import TestResult

_CONFIG_NAMES = (
    "playwright.config.ts",
    "playwright.config.js",
    "playwright.config.mjs",
)
# Playwright ghi screenshot/video/trace vào test-results/ (mặc định)
_EVIDENCE_DIR = "test-results"
_EVIDENCE_SUFFIXES = (".png", ".webm", ".zip")
_MAX_EVIDENCE = 20


def collect_browser_evidence(worktree_path: str) -> tuple[str, ...]:
    """Screenshot/video/trace Playwright vừa sinh ra → đường dẫn tuyệt đối."""
    results_dir = Path(worktree_path) / _EVIDENCE_DIR
    if not results_dir.is_dir():
        return ()
    found = sorted(
        f for f in results_dir.rglob("*") if f.is_file() and f.suffix.lower() in _EVIDENCE_SUFFIXES
    )
    return tuple(str(f.resolve()) for f in found[:_MAX_EVIDENCE])


def has_playwright_setup(worktree_path: str) -> bool:
    root = Path(worktree_path)
    if any((root / name).is_file() for name in _CONFIG_NAMES):
        return True
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            data = json.loads(pkg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        return "@playwright/test" in deps
    return False


class PlaywrightBrowserVerifier:
    def __init__(self, timeout_seconds: int = 600) -> None:
        self._timeout = timeout_seconds

    def applicable(self, worktree_path: str) -> bool:
        return has_playwright_setup(worktree_path)

    async def run(self, worktree_path: str) -> TestResult:
        proc = await asyncio.create_subprocess_shell(
            "npx playwright test --reporter=line",
            cwd=worktree_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=self._timeout)
        except TimeoutError:
            proc.kill()
            return TestResult(
                passed=False,
                exit_code=-1,
                summary=f"playwright timeout sau {self._timeout}s",
                artifact_paths=collect_browser_evidence(worktree_path),
            )
        output = stdout.decode("utf-8", errors="replace")
        lines = [ln for ln in output.strip().splitlines() if ln.strip()]
        return TestResult(
            passed=proc.returncode == 0,
            exit_code=proc.returncode or 0,
            summary=f"browser: {lines[-1] if lines else 'no output'}",
            output_tail=output[-4000:],
            artifact_paths=collect_browser_evidence(worktree_path),
        )
