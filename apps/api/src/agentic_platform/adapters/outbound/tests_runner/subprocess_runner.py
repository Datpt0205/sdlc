"""SubprocessTestRunner — chạy verification gate deterministic trong worktree.

Chọn lệnh test theo thứ tự:
1. Lệnh human chỉ định cho run (`test_command`) — repo lạ thì con người biết rõ nhất.
2. Venv của repo đích (`<repo>/.venv`) — vì dependency của dự án nằm ở đó, không
   phải ở venv của control plane.
3. `package.json` có script `test` → npm test.
4. Python đang chạy control plane (chỉ hợp cho repo zero-dependency như fixture).

Phân biệt LỖI MÔI TRƯỜNG với LỖI CODE, hai dấu hiệu:
- exit 2/3/4 = collection error / internal error / sai tham số;
- exit 1 nhưng CHỈ có ERROR, không test nào passed/failed → hỏng ở fixture setup
  (thiếu DB, thiếu credentials…), không phải agent viết sai.
Cả hai đều được đánh dấu `environment_error` để pipeline dừng hỏi người thay vì
đốt repair budget cho thứ agent không sửa được.

Credentials cho test (DB…) truyền qua `TEST_ENV_FILE` → nạp vào env của tiến
trình pytest. KHÔNG copy file secret vào worktree: worktree là nơi agent ghi
được và mọi file ở đó đều có nguy cơ lọt vào diff/commit.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import sys
from pathlib import Path

from agentic_platform.application.dto import TestResult

# KHÔNG thêm -q: nhiều repo đã có addopts="-q"; cộng thành -qq thì pytest bỏ
# luôn dòng tổng kết ("N errors in Xs") và mình mất tín hiệu để phân loại lỗi.
_PYTEST_ARGS = ("-m", "pytest", "--no-header", "--tb=short", "-p", "no:cacheprovider")
# pytest: 0 = pass, 1 = có test đỏ, 2 = interrupted (collection error),
# 3 = internal error, 4 = usage error, 5 = không có test nào.
_ENVIRONMENT_EXIT_CODES = frozenset({2, 3, 4})
_PASSING_EXIT_CODES = frozenset({0, 5})


_COUNT_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors|xfailed|xpassed)")


def parse_pytest_outcome(output: str) -> dict[str, int]:
    """Đọc dòng tổng kết của pytest → {passed, failed, errors}.

    Dòng tổng kết là dòng cuối có dạng `... in 1.23s`; quét từ dưới lên để
    không dính các dòng ERROR liệt kê ở giữa."""
    counts = {"passed": 0, "failed": 0, "errors": 0}
    for line in reversed(output.strip().splitlines()):
        if " in " not in line or not _COUNT_RE.search(line):
            continue
        for number, kind in _COUNT_RE.findall(line):
            key = "errors" if kind.startswith("error") else kind
            if key in counts:
                counts[key] = int(number)
        return counts

    # -qq: pytest không in dòng tổng kết → đếm dòng trong "short test summary".
    for line in output.splitlines():
        if line.startswith("ERROR "):
            counts["errors"] += 1
        elif line.startswith("FAILED "):
            counts["failed"] += 1
        elif line.startswith("PASSED "):
            counts["passed"] += 1
    return counts


def is_environment_failure(exit_code: int, output: str) -> bool:
    """True = hạ tầng/cấu hình hỏng chứ không phải code sai."""
    if exit_code in _ENVIRONMENT_EXIT_CODES:
        return True
    if exit_code != 1:
        return False
    counts = parse_pytest_outcome(output)
    # Chỉ toàn ERROR, không test nào chạy được ⇒ fixture/hạ tầng hỏng.
    return counts["errors"] > 0 and counts["passed"] == 0 and counts["failed"] == 0


def load_test_env(env_file: str) -> dict[str, str]:
    """Nạp biến môi trường cho tiến trình test (chỉ tên biến mới được log)."""
    if not env_file:
        return {}
    path = Path(env_file)
    if not path.is_file():
        return {}
    from dotenv import dotenv_values

    return {k: v for k, v in dotenv_values(path).items() if v is not None}


def _venv_python(repo_path: str) -> Path | None:
    for rel in ("Scripts/python.exe", "bin/python"):
        candidate = Path(repo_path) / ".venv" / rel
        if candidate.is_file():
            return candidate
    return None


def _has_npm_test(worktree_path: str) -> bool:
    pkg = Path(worktree_path) / "package.json"
    if not pkg.is_file():
        return False
    try:
        data = json.loads(pkg.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return bool((data.get("scripts") or {}).get("test"))


def resolve_test_command(
    worktree_path: str, repository_path: str = "", command: str = ""
) -> list[str]:
    """Argv để chạy verification gate — pure function nên test được."""
    if command.strip():
        return shlex.split(command, posix=False)
    if repository_path:
        python = _venv_python(repository_path)
        if python is not None:
            return [str(python), *_PYTEST_ARGS]
    if _has_npm_test(worktree_path):
        return ["npm", "test"]
    return [sys.executable, *_PYTEST_ARGS]


class SubprocessTestRunner:
    def __init__(self, timeout_seconds: int = 300, env_file: str = "") -> None:
        self._timeout = timeout_seconds
        self._env_file = env_file

    async def run_tests(
        self, worktree_path: str, repository_path: str = "", command: str = ""
    ) -> TestResult:
        argv = resolve_test_command(worktree_path, repository_path, command)
        extra_env = load_test_env(self._env_file)
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=worktree_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                env={**os.environ, **extra_env} if extra_env else None,
            )
        except OSError as exc:
            return TestResult(
                passed=False,
                exit_code=-1,
                summary=f"không chạy được lệnh test: {' '.join(argv[:2])} — {exc}",
                environment_error=True,
            )
        try:
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=self._timeout)
        except TimeoutError:
            proc.kill()
            return TestResult(
                passed=False,
                exit_code=-1,
                summary=f"test timeout sau {self._timeout}s",
            )
        output = stdout.decode("utf-8", errors="replace")
        lines = [ln for ln in output.strip().splitlines() if ln.strip()]
        summary = lines[-1] if lines else "no output"
        code = proc.returncode or 0
        environment_error = is_environment_failure(code, output)
        if environment_error:
            counts = parse_pytest_outcome(output)
            detail = (
                f"{counts['errors']} lỗi setup, 0 test chạy được"
                if counts["errors"]
                else f"exit {code}"
            )
            summary = f"môi trường test chưa chạy được ({detail}): {summary}"
        return TestResult(
            passed=code in _PASSING_EXIT_CODES,
            exit_code=code,
            summary=summary,
            output_tail=output[-4000:],
            environment_error=environment_error,
        )
