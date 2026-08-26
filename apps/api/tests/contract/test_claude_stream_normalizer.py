"""Contract test — Claude Code stream-json fixture → normalized events."""

from __future__ import annotations

import json
from pathlib import Path

from agentic_platform.adapters.outbound.claude_code.normalizer import (
    normalize_stream_line,
)

FIXTURE = Path(__file__).parent / "fixtures" / "claude_stream.jsonl"


def load_events():
    events = []
    for line in FIXTURE.read_text(encoding="utf-8").splitlines():
        if line.strip():
            events.extend(normalize_stream_line(json.loads(line)))
    return events


def test_init_becomes_session_started() -> None:
    events = load_events()
    assert events[0].type == "session_started"
    assert events[0].payload["provider"] == "claude_code"
    assert events[0].payload["model"] == "claude-sonnet-5"


def test_tool_use_and_result_are_paired() -> None:
    events = load_events()
    started = [e for e in events if e.type == "tool_started"]
    completed = [e for e in events if e.type == "tool_completed"]
    assert {e.payload["tool"] for e in started} == {"Read", "Edit", "Bash"}
    started_ids = {e.payload["tool_use_id"] for e in started}
    completed_ids = {e.payload["tool_use_id"] for e in completed}
    assert completed_ids <= started_ids


def test_edit_emits_file_changed() -> None:
    events = load_events()
    changed = [e for e in events if e.type == "file_changed"]
    assert changed and changed[0].payload["path"].endswith("app.py")


def test_api_retry_normalized() -> None:
    events = load_events()
    retries = [e for e in events if e.type == "retry"]
    assert len(retries) == 1
    assert retries[0].payload["attempt"] == 2


def test_result_yields_usage_and_completion() -> None:
    events = load_events()
    assert events[-2].type == "usage"
    assert events[-2].payload["turns"] == 6
    assert events[-1].type == "session_completed"
    assert events[-1].payload["success"] is True


def test_error_result_marks_failure() -> None:
    obj = {
        "type": "result",
        "is_error": True,
        "result": "budget exceeded",
        "num_turns": 40,
        "usage": {},
    }
    events = normalize_stream_line(obj)
    assert events[-1].payload["success"] is False
    assert "budget" in events[-1].payload["error"]


def test_unknown_lines_ignored() -> None:
    assert normalize_stream_line({"type": "weird_future_thing"}) == []


def test_usage_uses_session_totals_not_last_call() -> None:
    """CLI báo `usage` của lần gọi CUỐI (input vài chục vì đã cache) —
    telemetry phải lấy `modelUsage` là tổng cả session, nếu không con số hiển thị
    cho người dùng sẽ sai lệch hoàn toàn."""
    events = normalize_stream_line(
        {
            "type": "result",
            "is_error": False,
            "num_turns": 10,
            "total_cost_usd": 0.5514,
            "usage": {"input_tokens": 10, "output_tokens": 42},
            "modelUsage": {
                "claude-opus-5": {
                    "inputTokens": 907,
                    "outputTokens": 1674,
                    "cacheReadInputTokens": 120_000,
                    "cacheCreationInputTokens": 36_248,
                }
            },
        }
    )
    usage = events[0].payload
    assert usage["input_tokens"] == 907, "không được lấy 10 của lần gọi cuối"
    assert usage["output_tokens"] == 1674
    assert usage["cache_read_tokens"] == 120_000
    assert usage["cache_creation_tokens"] == 36_248
    assert usage["models"] == ["claude-opus-5"]
    assert usage["cost_usd"] == 0.5514, "chi phí do CLI tự tính, ta chỉ đọc lại"


def test_usage_falls_back_when_model_usage_missing() -> None:
    events = normalize_stream_line(
        {
            "type": "result",
            "is_error": False,
            "usage": {"input_tokens": 5, "output_tokens": 7, "cache_read_input_tokens": 9},
        }
    )
    usage = events[0].payload
    assert (usage["input_tokens"], usage["output_tokens"], usage["cache_read_tokens"]) == (5, 7, 9)
