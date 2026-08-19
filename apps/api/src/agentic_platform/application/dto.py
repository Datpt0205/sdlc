"""DTO cho application boundary — plain dataclasses, không Pydantic."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CreateRunInput:
    repository_path: str
    base_branch: str
    spec_path: str
    run_title: str | None = None
    figma_url: str | None = None
    github_context_url: str | None = None
    additional_context_paths: tuple[str, ...] = ()
    model_profile: str = "default"
    max_coding_turns: int = 40
    max_repair_loops: int = 2
    max_runtime_minutes: int = 30
    require_commit_approval: bool = True
    allow_github_write: bool = False
    create_isolated_worktree: bool = True
    run_tests: bool = True


@dataclass(frozen=True)
class TestResult:
    __test__ = False  # không phải pytest test class

    passed: bool
    exit_code: int
    summary: str
    output_tail: str = ""


@dataclass(frozen=True)
class CodingExecutionRequest:
    run_id: str
    worktree_path: str
    spec_markdown: str
    plan_items: tuple[dict, ...] = ()
    task_prompt: str = ""
    max_turns: int = 40
    is_repair: bool = False
    failure_context: str | None = None


@dataclass(frozen=True)
class CodingAgentEvent:
    """Normalized event từ coding executor (Claude Code CLI / mock / SDK)."""

    # session_started | message | tool_started | tool_completed | file_changed
    # | subagent_started | subagent_completed | retry | usage | session_completed
    type: str
    payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ReviewFinding:
    """Structured finding contract (PLAN.md §7.2) — chung cho mọi reviewer."""

    severity: str  # low | medium | high | critical
    title: str
    evidence: tuple[str, ...] = ()
    recommended_action: str = ""


@dataclass(frozen=True)
class ReviewResult:
    reviewer: str
    status: str  # pass | warning | block
    summary: str = ""
    findings: tuple[ReviewFinding, ...] = ()


@dataclass(frozen=True)
class ReviewRequest:
    """Context cho một reviewer — read-only với source (ADR-012)."""

    run_id: str
    worktree_path: str
    spec_markdown: str
    diff_text: str
    changed_paths: tuple[str, ...]
    acceptance_refs: tuple[str, ...]
    plan_items: tuple[dict, ...]
    tests_passed: bool


@dataclass(frozen=True)
class DiffView:
    files: tuple[dict, ...]
    additions: int
    deletions: int
    text: str
