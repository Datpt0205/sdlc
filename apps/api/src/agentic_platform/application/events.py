"""RunEvent — envelope chuẩn cho mọi execution telemetry (PLAN.md §16).

Append-only: sequence do EventRepository cấp khi persist; không update/delete
event lịch sử. UI reconstruct state = snapshot + event stream.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


class EventSource:
    DEEP_AGENT = "deep_agent"
    CLAUDE_CODE = "claude_code"
    HOOK = "hook"
    GIT = "git"
    TEST = "test"
    MCP = "mcp"
    SYSTEM = "system"


class ActorType:
    MAIN_AGENT = "main_agent"
    SUBAGENT = "subagent"
    CODING_AGENT = "coding_agent"
    TOOL = "tool"
    HUMAN = "human"
    SYSTEM = "system"


@dataclass(frozen=True)
class RunEvent:
    run_id: str
    type: str
    source: str = EventSource.SYSTEM
    actor_type: str = ActorType.SYSTEM
    actor_id: str = "system"
    payload: dict = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    sequence: int = 0  # gán bởi EventRepository.append
    timestamp: str = ""  # ISO-8601 UTC — gán khi append
    trace_id: str | None = None
    span_id: str | None = None


# ── Event types Phase 1 (PLAN.md §16.2) ─────────────────────────────
class EventType:
    RUN_CREATED = "run.created"
    RUN_STARTED = "run.started"
    RUN_PHASE_CHANGED = "run.phase_changed"
    RUN_COMPLETED = "run.completed"
    RUN_FAILED = "run.failed"
    RUN_BLOCKED = "run.blocked"
    RUN_CANCELLED = "run.cancelled"

    PLAN_CREATED = "plan.created"
    PLAN_UPDATED = "plan.updated"
    PLAN_ITEM_STARTED = "plan.item_started"
    PLAN_ITEM_COMPLETED = "plan.item_completed"

    SUBAGENT_STARTED = "subagent.started"
    SUBAGENT_COMPLETED = "subagent.completed"

    TOOL_STARTED = "tool.started"
    TOOL_COMPLETED = "tool.completed"
    TOOL_FAILED = "tool.failed"

    MCP_CONNECTED = "mcp.connected"
    MCP_TOOL_STARTED = "mcp.tool_started"
    MCP_TOOL_COMPLETED = "mcp.tool_completed"
    MCP_TOOL_FAILED = "mcp.tool_failed"

    CAPABILITIES_ATTACHED = "capabilities.attached"

    ARTIFACT_CREATED = "artifact.created"
    FILESYSTEM_CHANGED = "filesystem.changed"

    CODING_SESSION_STARTED = "coding.session_started"
    CODING_MESSAGE = "coding.message"
    CODING_TOOL_STARTED = "coding.tool_started"
    CODING_TOOL_COMPLETED = "coding.tool_completed"
    CODING_SUBAGENT_STARTED = "coding.subagent_started"
    CODING_SUBAGENT_COMPLETED = "coding.subagent_completed"
    CODING_RETRY = "coding.retry"
    CODING_USAGE = "coding.usage"
    CODING_SESSION_COMPLETED = "coding.session_completed"

    GIT_WORKTREE_CREATED = "git.worktree_created"
    GIT_DIFF_UPDATED = "git.diff_updated"
    GIT_COMMIT_REQUESTED = "git.commit_requested"
    GIT_COMMIT_COMPLETED = "git.commit_completed"
    GIT_PUSH_REQUESTED = "git.push_requested"
    GIT_PUSH_COMPLETED = "git.push_completed"

    GITHUB_PR_REQUESTED = "github.pr_requested"
    GITHUB_PR_CREATED = "github.pr_created"

    TEST_STARTED = "test.started"
    TEST_COMPLETED = "test.completed"
    TEST_FAILED = "test.failed"

    REVIEW_STARTED = "review.started"
    REVIEW_COMPLETED = "review.completed"

    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_APPROVED = "approval.approved"
    APPROVAL_REJECTED = "approval.rejected"

    BUDGET_EXCEEDED = "budget.exceeded"

    ERROR_RAISED = "error.raised"
