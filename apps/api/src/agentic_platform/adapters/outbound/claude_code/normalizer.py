"""Normalizer: Claude Code stream-json → CodingAgentEvent.

Pure function, test được bằng fixture (tests/contract). Raw Claude schema
KHÔNG được leak ra ngoài adapter này (rule adapters.md).
"""

from __future__ import annotations

from typing import Any

from agentic_platform.application.dto import CodingAgentEvent

_FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def normalize_stream_line(obj: dict[str, Any]) -> list[CodingAgentEvent]:
    """Một dòng stream-json → 0..n normalized events."""
    msg_type = obj.get("type")

    if msg_type == "system":
        subtype = obj.get("subtype")
        if subtype == "init":
            return [
                CodingAgentEvent(
                    "session_started",
                    {
                        "provider": "claude_code",
                        "session_id": obj.get("session_id"),
                        "model": obj.get("model"),
                        "cwd": obj.get("cwd"),
                        "tools": obj.get("tools", [])[:50],
                    },
                )
            ]
        if subtype == "api_retry":
            return [
                CodingAgentEvent(
                    "retry",
                    {"attempt": obj.get("attempt"), "message": obj.get("message")},
                )
            ]
        return []

    if msg_type == "assistant":
        return _normalize_assistant(obj)

    if msg_type == "user":
        return _normalize_tool_results(obj)

    if msg_type == "result":
        return [
            CodingAgentEvent("usage", _normalize_usage(obj)),
            CodingAgentEvent(
                "session_completed",
                {
                    "success": not obj.get("is_error", False),
                    "result": (obj.get("result") or "")[:2000],
                    "error": (obj.get("result") or "")[:500] if obj.get("is_error") else None,
                },
            ),
        ]

    return []


def _normalize_usage(obj: dict[str, Any]) -> dict[str, Any]:
    """Usage của CẢ session, do CLI tự tính — ta chỉ đọc lại, không ước lượng.

    `usage` trong result chỉ là số của lần gọi API CUỐI (input_tokens ở đó
    thường vài chục vì phần lớn context đã cache) → hiển thị nó sẽ sai lệch.
    `modelUsage` mới là tổng theo từng model cho cả session.
    """
    models = obj.get("modelUsage") or {}
    if models:
        return {
            "input_tokens": sum(int(m.get("inputTokens") or 0) for m in models.values()),
            "output_tokens": sum(int(m.get("outputTokens") or 0) for m in models.values()),
            "cache_read_tokens": sum(
                int(m.get("cacheReadInputTokens") or 0) for m in models.values()
            ),
            "cache_creation_tokens": sum(
                int(m.get("cacheCreationInputTokens") or 0) for m in models.values()
            ),
            "models": sorted(models),
            "turns": obj.get("num_turns"),
            "cost_usd": obj.get("total_cost_usd"),
            "duration_ms": obj.get("duration_ms"),
        }
    usage = obj.get("usage") or {}
    return {
        "input_tokens": usage.get("input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cache_read_tokens": usage.get("cache_read_input_tokens"),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens"),
        "models": [],
        "turns": obj.get("num_turns"),
        "cost_usd": obj.get("total_cost_usd"),
        "duration_ms": obj.get("duration_ms"),
    }


def _normalize_assistant(obj: dict[str, Any]) -> list[CodingAgentEvent]:
    events: list[CodingAgentEvent] = []
    message = obj.get("message") or {}
    side = bool(obj.get("parent_tool_use_id"))
    for block in message.get("content") or []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and block.get("text", "").strip():
            events.append(
                CodingAgentEvent("message", {"text": block["text"][:2000], "subagent": side})
            )
        elif block.get("type") == "tool_use":
            name = block.get("name", "?")
            tool_input = block.get("input") or {}
            if name in ("Task", "Agent"):
                events.append(
                    CodingAgentEvent(
                        "subagent_started",
                        {
                            "tool_use_id": block.get("id"),
                            "description": tool_input.get("description", ""),
                            "subagent_type": tool_input.get("subagent_type", ""),
                        },
                    )
                )
            else:
                events.append(
                    CodingAgentEvent(
                        "tool_started",
                        {
                            "tool": name,
                            "tool_use_id": block.get("id"),
                            "summary": _summarize_input(name, tool_input),
                            "subagent": side,
                        },
                    )
                )
                if name in _FILE_TOOLS and tool_input.get("file_path"):
                    events.append(
                        CodingAgentEvent(
                            "file_changed",
                            {
                                "path": tool_input["file_path"],
                                "operation": "added" if name == "Write" else "modified",
                            },
                        )
                    )
    return events


def _normalize_tool_results(obj: dict[str, Any]) -> list[CodingAgentEvent]:
    events: list[CodingAgentEvent] = []
    message = obj.get("message") or {}
    content = message.get("content")
    if not isinstance(content, list):
        return events
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_result":
            events.append(
                CodingAgentEvent(
                    "tool_completed",
                    {
                        "tool_use_id": block.get("tool_use_id"),
                        "status": "err" if block.get("is_error") else "ok",
                    },
                )
            )
    return events


def _summarize_input(tool: str, tool_input: dict[str, Any]) -> str:
    if tool in {"Read", "Edit", "Write", "MultiEdit"}:
        return str(tool_input.get("file_path", ""))[:200]
    if tool == "Bash":
        return str(tool_input.get("description") or tool_input.get("command", ""))[:200]
    if tool in {"Grep", "Glob"}:
        return f"pattern: {tool_input.get('pattern', '')}"[:200]
    if tool == "Skill":
        return f"skill: {tool_input.get('skill', '?')}"
    return str(tool_input)[:200]
