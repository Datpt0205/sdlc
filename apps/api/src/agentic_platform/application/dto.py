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
    max_subagents: int = 10
    max_model_budget_usd: float | None = None
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    mcp_servers: tuple[str, ...] = ()
    require_commit_approval: bool = True
    allow_github_write: bool = False
    create_isolated_worktree: bool = True
    run_tests: bool = True
    test_command: str = ""


@dataclass(frozen=True)
class TestResult:
    __test__ = False  # không phải pytest test class

    passed: bool
    exit_code: int
    summary: str
    output_tail: str = ""
    # File thật do runner sinh ra (screenshot/trace/report) — pipeline copy vào
    # run workspace thành artifact, không giữ đường dẫn tạm trong worktree.
    artifact_paths: tuple[str, ...] = ()
    # True = môi trường test hỏng (import/collection/usage error), KHÔNG phải
    # agent viết sai ⇒ không đưa vào repair loop.
    environment_error: bool = False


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
    # Capability bundle nằm NGOÀI worktree ⇒ không lọt vào diff/commit/PR.
    plugin_dir: str | None = None
    mcp_config_path: str | None = None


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


@dataclass(frozen=True)
class RunArtifact:
    """Artifact của một run (PLAN.md §18.1 bảng `artifacts`)."""

    run_id: str
    kind: str
    path: str
    relative_path: str
    size_bytes: int = 0
    created_at: str = ""
    id: int | None = None


@dataclass(frozen=True)
class CodingSessionRecord:
    """Một phiên coding executor (PLAN.md §18.1 bảng `coding_sessions`)."""

    run_id: str
    session_index: int
    provider: str
    is_repair: bool = False
    started_at: str = ""
    completed_at: str | None = None
    success: bool | None = None
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    error: str | None = None
    id: int | None = None


@dataclass(frozen=True)
class PullRequestRequest:
    """Input cho external write tạo PR (chỉ chạy sau approval — ADR-008)."""

    remote_url: str
    head_branch: str
    base_branch: str
    title: str
    body: str


@dataclass(frozen=True)
class RunMetrics:
    """Execution metrics derive từ run state + event log (PLAN.md §40 Phase 6).

    Một nguồn sự thật: mọi con số ở đây tính từ `run_events`, UI chỉ hiển thị."""

    run_id: str
    run_title: str | None
    status: str
    phase: str
    duration_seconds: float | None
    main_agent_tasks: int
    subagent_runs: int
    coding_sessions: int
    coding_turns: int
    tool_calls: int
    mcp_calls: int
    files_changed: int
    tests_run: int
    tests_passed: int
    repair_loops: int
    acceptance_total: int
    acceptance_covered: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    cost_usd: float
    events_total: int


@dataclass(frozen=True)
class CapabilityInfo:
    """Một skill / subagent / MCP server có trong catalog."""

    kind: str  # skill | agent | mcp_server
    name: str
    description: str = ""
    requires_env: tuple[str, ...] = ()
    source_path: str = ""


@dataclass(frozen=True)
class CapabilitySelection:
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    mcp_servers: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return not (self.skills or self.agents or self.mcp_servers)


@dataclass(frozen=True)
class CapabilityBundle:
    """Bundle đã materialize cho một run — đường dẫn truyền vào Claude Code CLI."""

    plugin_dir: str | None = None
    mcp_config_path: str | None = None
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    mcp_servers: tuple[str, ...] = ()
    # Tên biến môi trường còn thiếu (CHỈ tên, không bao giờ giá trị — ADR-009)
    missing_env: tuple[str, ...] = ()

    @property
    def is_empty(self) -> bool:
        return self.plugin_dir is None and self.mcp_config_path is None


@dataclass(frozen=True)
class SpecSummary:
    """Spec có sẵn trong thư mục specs — để human chọn thay vì gõ path."""

    path: str
    filename: str
    title: str
    acceptance_count: int = 0
    ready: bool = False


@dataclass(frozen=True)
class UsageTotals:
    """Tổng usage quan sát được trên toàn bộ run (từ event coding.usage)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    coding_sessions: int = 0


@dataclass(frozen=True)
class RecentEvent:
    """Một dòng trace xuyên run cho dashboard."""

    run_id: str
    run_title: str | None
    sequence: int
    timestamp: str
    type: str
    actor_id: str
    payload: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RunOverview:
    """Trạng thái tổng của control plane — dashboard đọc từ đây."""

    total: int = 0
    running: int = 0
    awaiting_approval: int = 0
    blocked: int = 0
    completed: int = 0
    failed: int = 0
    usage: UsageTotals = field(default_factory=UsageTotals)
    recent_events: tuple[RecentEvent, ...] = ()
