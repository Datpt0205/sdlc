"""Unit — ClaudeCodeCliAdapter: cờ CLI + xử lý session không trả kết quả."""

from __future__ import annotations

import pytest

from agentic_platform.adapters.outbound.claude_code import cli_adapter
from agentic_platform.adapters.outbound.claude_code.cli_adapter import ClaudeCodeCliAdapter
from agentic_platform.application.dto import CodingExecutionRequest
from agentic_platform.application.errors import CodingAgentError

REQUEST = CodingExecutionRequest(
    run_id="r1", worktree_path="C:/wt", spec_markdown="# spec", task_prompt="do it"
)


class FakeStream:
    """stdout giả: yield từng dòng bytes rồi hết."""

    def __init__(self, lines: list[bytes]) -> None:
        self._lines = lines

    def __aiter__(self):
        return self._iter()

    async def _iter(self):
        for line in self._lines:
            yield line

    async def read(self) -> bytes:
        return b"".join(self._lines)


class FakeStdin:
    def __init__(self) -> None:
        self.written = b""
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written += data

    async def drain(self) -> None: ...

    def close(self) -> None:
        self.closed = True


class FakeProc:
    def __init__(self, stdout_lines: list[bytes], returncode: int, stderr: bytes = b"") -> None:
        self.stdout = FakeStream(stdout_lines)
        self.stderr = FakeStream([stderr])
        self.stdin = FakeStdin()
        self.returncode = returncode

    async def wait(self) -> int:
        return self.returncode

    def kill(self) -> None: ...


def _patch(monkeypatch, proc: FakeProc) -> None:
    monkeypatch.setattr(cli_adapter.shutil, "which", lambda _: "C:/bin/claude.exe")

    async def fake_exec(*args, **kwargs):
        return proc

    monkeypatch.setattr(cli_adapter.asyncio, "create_subprocess_exec", fake_exec)


async def _collect(adapter: ClaudeCodeCliAdapter) -> list:
    return [ev async for ev in adapter.execute(REQUEST)]


async def test_missing_binary_raises_coding_agent_error(monkeypatch) -> None:
    monkeypatch.setattr(cli_adapter.shutil, "which", lambda _: None)
    with pytest.raises(CodingAgentError, match="không tìm thấy"):
        await _collect(ClaudeCodeCliAdapter())


async def test_silent_exit_zero_is_reported_as_failed_session(monkeypatch) -> None:
    """claude thoát 0 mà không stream gì ⇒ phải báo fail, không im lặng."""
    _patch(monkeypatch, FakeProc(stdout_lines=[], returncode=0))
    events = await _collect(ClaudeCodeCliAdapter())

    assert len(events) == 1
    assert events[0].type == "session_completed"
    assert events[0].payload["success"] is False
    assert "không trả stream-json" in events[0].payload["error"]


async def test_nonzero_exit_surfaces_stderr(monkeypatch) -> None:
    _patch(monkeypatch, FakeProc(stdout_lines=[], returncode=1, stderr=b"not logged in"))
    events = await _collect(ClaudeCodeCliAdapter())

    assert events[0].payload["success"] is False
    assert "not logged in" in events[0].payload["error"]


async def test_result_line_ends_session_without_extra_error(monkeypatch) -> None:
    result = (
        b'{"type":"result","subtype":"success","is_error":false,"result":"done",'
        b'"num_turns":3,"total_cost_usd":0.02,"usage":{"input_tokens":10,"output_tokens":5}}\n'
    )
    _patch(monkeypatch, FakeProc(stdout_lines=[result], returncode=0))
    events = await _collect(ClaudeCodeCliAdapter())

    kinds = [e.type for e in events]
    assert kinds == ["usage", "session_completed"]
    assert events[-1].payload["success"] is True


async def test_prompt_goes_through_stdin_not_argv(monkeypatch) -> None:
    """Windows: prompt nhiều dòng qua argv bị shim claude.CMD băm nát."""
    captured: dict = {}
    proc = FakeProc(stdout_lines=[], returncode=0)
    monkeypatch.setattr(cli_adapter.shutil, "which", lambda _: "C:/bin/claude.exe")

    async def fake_exec(*args, **kwargs):
        captured["args"] = args
        return proc

    monkeypatch.setattr(cli_adapter.asyncio, "create_subprocess_exec", fake_exec)
    request = CodingExecutionRequest(
        run_id="r1",
        worktree_path="C:/wt",
        spec_markdown="# spec",
        task_prompt="dòng 1\ndòng 2 — có tiếng Việt",
    )
    [ev async for ev in ClaudeCodeCliAdapter().execute(request)]

    assert all("dòng 1" not in str(a) for a in captured["args"]), "prompt không được vào argv"
    assert proc.stdin.written.decode("utf-8") == request.task_prompt
    assert proc.stdin.closed, "phải đóng stdin để CLI thấy EOF"


def test_args_have_no_positional_prompt() -> None:
    args = cli_adapter.build_claude_args("claude", REQUEST)
    assert args[1] == "-p"
    assert args[2].startswith("--"), "sau -p phải là cờ, không phải prompt"
