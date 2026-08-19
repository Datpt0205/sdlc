"""SubprocessTestRunner — chạy pytest deterministic trong worktree.

Dùng python của backend venv (đã có pytest) để fixture repo không cần venv riêng.
"""

from __future__ import annotations

import asyncio
import sys

from agentic_platform.application.dto import TestResult


class SubprocessTestRunner:
    def __init__(self, timeout_seconds: int = 300) -> None:
        self._timeout = timeout_seconds

    async def run_tests(self, worktree_path: str) -> TestResult:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--no-header",
            "-p",
            "no:cacheprovider",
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
                summary=f"pytest timeout sau {self._timeout}s",
            )
        output = stdout.decode("utf-8", errors="replace")
        lines = [ln for ln in output.strip().splitlines() if ln.strip()]
        summary = lines[-1] if lines else "no output"
        # exit code 5 = không có test nào — coi là pass (repo chưa có test suite)
        passed = proc.returncode in (0, 5)
        return TestResult(
            passed=passed,
            exit_code=proc.returncode or 0,
            summary=summary,
            output_tail=output[-4000:],
        )
