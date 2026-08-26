"""ClaudeCodeCliAdapter — CodingAgentPort qua Claude Code CLI print mode.

    <prompt qua stdin> | claude -p --output-format stream-json --verbose ...

Prompt đi qua STDIN, KHÔNG qua argv: trên Windows `claude` là shim `claude.CMD`,
prompt nhiều dòng/có ký tự đặc biệt bị cmd.exe băm nát — hậu quả quan sát được
là các cờ phía sau (kể cả --output-format) bị mất, CLI in text thường và adapter
không parse được gì.

Parse stream-json line-by-line, normalize qua normalizer.py. Domain/application
không biết lệnh `claude` là gì (ADR-002).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import shutil
from collections.abc import AsyncIterator

from agentic_platform.application.dto import CodingAgentEvent, CodingExecutionRequest
from agentic_platform.application.errors import CodingAgentError

from .normalizer import normalize_stream_line

logger = logging.getLogger(__name__)


def build_claude_args(
    binary: str, request: CodingExecutionRequest, settings_path: str | None = None
) -> list[str]:
    """Argv cho một coding session — pure function nên test được không cần chạy claude.

    KHÔNG chứa prompt (prompt đi qua stdin — xem docstring module).
    Skill/subagent đi qua `--plugin-dir` (session-only) và MCP qua `--mcp-config`
    + `--strict-mcp-config`: cả hai nằm NGOÀI worktree nên repo đích không dính
    file lạ vào diff/commit/PR.
    """
    args = [
        binary,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--max-turns",
        str(request.max_turns),
        "--permission-mode",
        "acceptEdits",
    ]
    if settings_path:
        # allowlist Bash + hook chặn lệnh phá hoại (infrastructure/session_policy.py)
        args += ["--settings", settings_path]
    if request.plugin_dir:
        args += ["--plugin-dir", request.plugin_dir]
    if request.mcp_config_path:
        args += ["--mcp-config", request.mcp_config_path, "--strict-mcp-config"]
    return args


async def _send_prompt(proc: asyncio.subprocess.Process, prompt: str) -> None:
    """Đẩy prompt qua stdin rồi đóng — CLI coi EOF là hết input."""
    if proc.stdin is None:
        return
    proc.stdin.write(prompt.encode("utf-8"))
    with contextlib.suppress(OSError, BrokenPipeError):
        await proc.stdin.drain()
    with contextlib.suppress(OSError, BrokenPipeError):
        proc.stdin.close()


class ClaudeCodeCliAdapter:
    def __init__(
        self,
        claude_bin: str = "claude",
        timeout_seconds: int = 1800,
        settings_path: str | None = None,
    ) -> None:
        self._claude_bin = claude_bin
        self._timeout = timeout_seconds
        self._settings_path = settings_path

    async def execute(self, request: CodingExecutionRequest) -> AsyncIterator[CodingAgentEvent]:
        binary = shutil.which(self._claude_bin)
        if binary is None:
            raise CodingAgentError(
                f"Claude Code CLI không tìm thấy: {self._claude_bin} — "
                "cài Claude Code hoặc dùng CODING_AGENT=mock"
            )

        # Retry logic: 3 attempts with exponential backoff
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            args = build_claude_args(binary, request, self._settings_path)
            env = {**os.environ, "RUN_ID": request.run_id}
            proc = await asyncio.create_subprocess_exec(
                *args,
                cwd=request.worktree_path,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )
            await _send_prompt(proc, request.task_prompt)
            assert proc.stdout is not None
            got_result = False
            stderr_data = b""

            try:
                async with asyncio.timeout(self._timeout):
                    async for raw_line in proc.stdout:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            logger.debug("Bỏ qua dòng non-JSON từ claude: %.120s", line)
                            continue
                        for event in normalize_stream_line(obj):
                            if event.type == "session_completed":
                                got_result = True
                            yield event
                    await proc.wait()
            except TimeoutError:
                proc.kill()
                if attempt < max_attempts:
                    logger.warning(f"Claude timeout (attempt {attempt}/{max_attempts}), retry...")
                    await asyncio.sleep(2 ** attempt)  # backoff
                    continue
                yield CodingAgentEvent(
                    "session_completed",
                    {"success": False, "error": f"claude timeout sau {self._timeout}s (3 retries exhausted)"},
                )
                return
            finally:
                if proc.returncode is None:
                    proc.kill()
                if proc.stderr is not None:
                    stderr_data = await proc.stderr.read()

            # Success if got result
            if got_result:
                return

            # Failed but got stderr detail
            detail = stderr_data.decode("utf-8", errors="replace").strip()
            if detail:
                logger.warning(f"Claude exit {proc.returncode} (attempt {attempt}/{max_attempts}): {detail[:200]}")

            # Retry if not last attempt
            if attempt < max_attempts:
                logger.info(f"Retrying claude execution (attempt {attempt}/{max_attempts})...")
                await asyncio.sleep(2 ** attempt)
                continue

            # Final failure after all retries
            yield CodingAgentEvent(
                "session_completed",
                {
                    "success": False,
                    "error": (
                        f"claude exit {proc.returncode} nhưng không trả stream-json (3 retries)"
                        + (f": {detail[-300:]}" if detail else " (đã chạy `claude` login chưa?)")
                    ),
                },
            )
