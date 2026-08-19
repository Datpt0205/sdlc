"""MockCodingAgentAdapter — CodingAgentPort không cần Claude CLI/API key.

Dùng cho: demo golden vertical slice trên fixture repo, application tests, và
môi trường chưa cài Claude Code. Với fixture `demo-python-app` (spec add
/health endpoint) nó implement thay đổi thật + test thật; với repo khác nó
ghi IMPLEMENTATION_NOTES.md để pipeline luôn có diff quan sát được.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

from agentic_platform.application.dto import CodingAgentEvent, CodingExecutionRequest

_HEALTH_HANDLER = '''

@route("/health")
def health() -> dict:
    """Liveness check — AC-01/AC-02."""
    return {"status": "ok"}
'''

_HEALTH_TEST = '''"""Tests cho GET /health (AC-01, AC-02, AC-03)."""

from app import handle


def test_health_returns_200() -> None:
    status, _ = handle("/health")
    assert status == 200


def test_health_body_is_status_ok() -> None:
    _, body = handle("/health")
    assert body == {"status": "ok"}
'''


class MockCodingAgentAdapter:
    async def execute(self, request: CodingExecutionRequest) -> AsyncIterator[CodingAgentEvent]:
        worktree = Path(request.worktree_path)
        yield CodingAgentEvent(
            "session_started",
            {"provider": "mock", "model": "mock-coding-agent", "cwd": str(worktree)},
        )
        await asyncio.sleep(0.05)

        app_file = worktree / "app.py"
        wants_health = "health" in request.spec_markdown.lower()

        if wants_health and app_file.is_file():
            async for ev in self._implement_health_endpoint(worktree, app_file):
                yield ev
        else:
            async for ev in self._write_notes(worktree, request):
                yield ev

        yield CodingAgentEvent(
            "usage",
            {"input_tokens": 0, "output_tokens": 0, "turns": 1, "cost_usd": 0.0},
        )
        yield CodingAgentEvent("session_completed", {"success": True})

    async def _implement_health_endpoint(
        self, worktree: Path, app_file: Path
    ) -> AsyncIterator[CodingAgentEvent]:
        yield CodingAgentEvent("tool_started", {"tool": "Read", "summary": "app.py"})
        content = app_file.read_text(encoding="utf-8")
        yield CodingAgentEvent(
            "tool_completed", {"tool": "Read", "summary": "app.py", "status": "ok"}
        )
        await asyncio.sleep(0.05)

        if "/health" not in content:
            yield CodingAgentEvent(
                "tool_started",
                {"tool": "Edit", "summary": "app.py — thêm route /health"},
            )
            app_file.write_text(content.rstrip() + _HEALTH_HANDLER, encoding="utf-8")
            yield CodingAgentEvent(
                "tool_completed", {"tool": "Edit", "summary": "app.py", "status": "ok"}
            )
            yield CodingAgentEvent("file_changed", {"path": "app.py", "operation": "modified"})
        await asyncio.sleep(0.05)

        tests_dir = worktree / "tests"
        tests_dir.mkdir(exist_ok=True)
        test_file = tests_dir / "test_health.py"
        yield CodingAgentEvent("tool_started", {"tool": "Write", "summary": "tests/test_health.py"})
        test_file.write_text(_HEALTH_TEST, encoding="utf-8")
        yield CodingAgentEvent(
            "tool_completed",
            {"tool": "Write", "summary": "tests/test_health.py", "status": "ok"},
        )
        yield CodingAgentEvent(
            "file_changed", {"path": "tests/test_health.py", "operation": "added"}
        )
        yield CodingAgentEvent(
            "message",
            {"text": "Implemented GET /health + tests covering AC-01..AC-03."},
        )

    async def _write_notes(
        self, worktree: Path, request: CodingExecutionRequest
    ) -> AsyncIterator[CodingAgentEvent]:
        notes = worktree / "IMPLEMENTATION_NOTES.md"
        yield CodingAgentEvent(
            "tool_started", {"tool": "Write", "summary": "IMPLEMENTATION_NOTES.md"}
        )
        plan_lines = "\n".join(f"- {it.get('id')}: {it.get('title')}" for it in request.plan_items)
        notes.write_text(
            "# Mock coding agent output\n\n"
            "Mock adapter không biết implement spec này tự động.\n"
            "Chạy với CODING_AGENT=claude_cli để dùng Claude Code thật.\n\n"
            f"## Plan nhận được\n{plan_lines}\n",
            encoding="utf-8",
        )
        yield CodingAgentEvent(
            "tool_completed",
            {"tool": "Write", "summary": "IMPLEMENTATION_NOTES.md", "status": "ok"},
        )
        yield CodingAgentEvent(
            "file_changed",
            {"path": "IMPLEMENTATION_NOTES.md", "operation": "added"},
        )
        yield CodingAgentEvent(
            "message",
            {"text": "Mock agent wrote IMPLEMENTATION_NOTES.md (unknown spec type)."},
        )
