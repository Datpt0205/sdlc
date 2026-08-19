"""ClaudeCodeCliAdapter — CodingAgentPort qua Claude Code CLI print mode.

    claude -p "<task>" --output-format stream-json --verbose ...

Parse stream-json line-by-line, normalize qua normalizer.py. Domain/application
không biết lệnh `claude` là gì (ADR-002).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
from collections.abc import AsyncIterator

from agentic_platform.application.dto import CodingAgentEvent, CodingExecutionRequest
from agentic_platform.application.errors import CodingAgentError

from .normalizer import normalize_stream_line

logger = logging.getLogger(__name__)


class ClaudeCodeCliAdapter:
    def __init__(self, claude_bin: str = "claude", timeout_seconds: int = 1800) -> None:
        self._claude_bin = claude_bin
        self._timeout = timeout_seconds

    async def execute(self, request: CodingExecutionRequest) -> AsyncIterator[CodingAgentEvent]:
        binary = shutil.which(self._claude_bin)
        if binary is None:
            raise CodingAgentError(
                f"Claude Code CLI không tìm thấy: {self._claude_bin} — "
                "cài Claude Code hoặc dùng CODING_AGENT=mock"
            )
        args = [
            binary,
            "-p",
            request.task_prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            str(request.max_turns),
            "--permission-mode",
            "acceptEdits",
        ]
        env = {**os.environ, "RUN_ID": request.run_id}
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=request.worktree_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        assert proc.stdout is not None
        got_result = False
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
            yield CodingAgentEvent(
                "session_completed",
                {"success": False, "error": f"claude timeout sau {self._timeout}s"},
            )
            return
        finally:
            if proc.returncode is None:
                proc.kill()

        if proc.returncode != 0 and not got_result:
            stderr = b""
            if proc.stderr is not None:
                stderr = await proc.stderr.read()
            yield CodingAgentEvent(
                "session_completed",
                {
                    "success": False,
                    "error": (
                        f"claude exit {proc.returncode}: "
                        f"{stderr.decode('utf-8', errors='replace')[-500:]}"
                    ),
                },
            )
