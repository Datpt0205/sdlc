"""Value objects của Execution context. Stdlib only."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum


def new_run_id() -> str:
    return str(uuid.uuid4())


class RunPhase(StrEnum):
    """State machine của một agentic coding run (PLAN.md §24)."""

    CREATED = "CREATED"
    PREFLIGHT = "PREFLIGHT"
    INPUT_VALIDATING = "INPUT_VALIDATING"
    INPUT_READY = "INPUT_READY"
    CONTEXT_GATHERING = "CONTEXT_GATHERING"
    PLANNING = "PLANNING"
    PLAN_READY = "PLAN_READY"
    CODING = "CODING"
    VERIFYING = "VERIFYING"
    REPAIRING = "REPAIRING"
    REVIEWING = "REVIEWING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    COMMITTING = "COMMITTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    BLOCKED = "BLOCKED"


TERMINAL_PHASES = frozenset({RunPhase.COMPLETED, RunPhase.FAILED, RunPhase.CANCELLED})

# BLOCKED resume được về các phase này (resume từ persisted state, không phải từ LLM memory)
RESUMABLE_PHASES = frozenset(
    {
        RunPhase.PREFLIGHT,
        RunPhase.INPUT_VALIDATING,
        RunPhase.CONTEXT_GATHERING,
        RunPhase.PLANNING,
        RunPhase.CODING,
        RunPhase.VERIFYING,
        RunPhase.REVIEWING,
    }
)

_STOP = {RunPhase.FAILED, RunPhase.CANCELLED, RunPhase.BLOCKED}

LEGAL_TRANSITIONS: dict[RunPhase, frozenset[RunPhase]] = {
    RunPhase.CREATED: frozenset({RunPhase.PREFLIGHT, RunPhase.CANCELLED}),
    RunPhase.PREFLIGHT: frozenset({RunPhase.INPUT_VALIDATING} | _STOP),
    RunPhase.INPUT_VALIDATING: frozenset({RunPhase.INPUT_READY} | _STOP),
    RunPhase.INPUT_READY: frozenset({RunPhase.CONTEXT_GATHERING} | _STOP),
    RunPhase.CONTEXT_GATHERING: frozenset({RunPhase.PLANNING} | _STOP),
    RunPhase.PLANNING: frozenset({RunPhase.PLAN_READY} | _STOP),
    RunPhase.PLAN_READY: frozenset({RunPhase.CODING} | _STOP),
    RunPhase.CODING: frozenset({RunPhase.VERIFYING} | _STOP),
    RunPhase.VERIFYING: frozenset({RunPhase.REVIEWING, RunPhase.REPAIRING} | _STOP),
    RunPhase.REPAIRING: frozenset({RunPhase.CODING} | _STOP),
    RunPhase.REVIEWING: frozenset({RunPhase.AWAITING_APPROVAL, RunPhase.REPAIRING} | _STOP),
    RunPhase.AWAITING_APPROVAL: frozenset(
        {RunPhase.COMMITTING, RunPhase.REPAIRING, RunPhase.CANCELLED, RunPhase.BLOCKED}
    ),
    RunPhase.COMMITTING: frozenset({RunPhase.COMPLETED, RunPhase.FAILED}),
    RunPhase.BLOCKED: frozenset(RESUMABLE_PHASES | {RunPhase.CANCELLED, RunPhase.FAILED}),
    RunPhase.COMPLETED: frozenset(),
    RunPhase.FAILED: frozenset(),
    RunPhase.CANCELLED: frozenset(),
}


class RunStatus(StrEnum):
    """Trạng thái thô cho danh sách run (derive từ phase, không lưu logic riêng)."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    BLOCKED = "BLOCKED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


def status_of(phase: RunPhase) -> RunStatus:
    if phase == RunPhase.CREATED:
        return RunStatus.PENDING
    if phase == RunPhase.AWAITING_APPROVAL:
        return RunStatus.AWAITING_APPROVAL
    if phase == RunPhase.BLOCKED:
        return RunStatus.BLOCKED
    if phase == RunPhase.COMPLETED:
        return RunStatus.COMPLETED
    if phase == RunPhase.FAILED:
        return RunStatus.FAILED
    if phase == RunPhase.CANCELLED:
        return RunStatus.CANCELLED
    return RunStatus.RUNNING


@dataclass(frozen=True)
class RepositoryLocation:
    path: str
    base_branch: str


@dataclass(frozen=True)
class ExecutionBudget:
    """Giới hạn cứng của một run (PLAN.md §37) — không để autonomous run vô hạn."""

    max_coding_turns: int = 40
    max_repair_loops: int = 2
    max_runtime_minutes: int = 30
    max_subagents: int = 10
    max_model_budget_usd: float | None = None


@dataclass(frozen=True)
class RunOptions:
    create_isolated_worktree: bool = True
    require_commit_approval: bool = True
    run_tests: bool = True
    allow_github_write: bool = False
    # Lệnh chạy verification gate; rỗng = adapter tự dò (venv repo / npm test).
    test_command: str = ""


@dataclass(frozen=True)
class SpecReference:
    """Approved spec đã được copy/hash vào run workspace (audit)."""

    original_path: str
    artifact_path: str
    sha256: str


@dataclass(frozen=True)
class RunCapabilities:
    """Skill/subagent/MCP mà human chọn cho run này (input, giống spec).

    Chỉ là DANH SÁCH TÊN — nội dung skill sống ở catalog trên filesystem, domain
    không biết đường dẫn hay format file."""

    skills: tuple[str, ...] = field(default_factory=tuple)
    agents: tuple[str, ...] = field(default_factory=tuple)
    mcp_servers: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_empty(self) -> bool:
        return not (self.skills or self.agents or self.mcp_servers)


@dataclass(frozen=True)
class RunContext:
    """Optional external context của một run."""

    figma_url: str | None = None
    github_context_url: str | None = None
    additional_context_paths: tuple[str, ...] = field(default_factory=tuple)
    capabilities: RunCapabilities = field(default_factory=RunCapabilities)
