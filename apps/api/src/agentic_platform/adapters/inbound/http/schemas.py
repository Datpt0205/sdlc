"""Pydantic schemas cho HTTP boundary — map DTO/domain ↔ JSON."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agentic_platform.application.dto import (
    CapabilityInfo,
    CodingSessionRecord,
    CreateRunInput,
    RunArtifact,
    RunMetrics,
    RunOverview,
    SpecSummary,
)
from agentic_platform.application.use_cases.maintenance import RetentionReport
from agentic_platform.application.use_cases.queries import RunSnapshot
from agentic_platform.domain.approval.approval import ApprovalRequest
from agentic_platform.domain.execution.run import ExecutionRun


class ExecutionBudgetBody(BaseModel):
    max_coding_turns: int = 40
    max_repair_loops: int = 2
    max_runtime_minutes: int = 30
    max_subagents: int = 10
    max_model_budget_usd: float | None = None


class CapabilitySelectionBody(BaseModel):
    """Skill/subagent/MCP human chọn cho run — chỉ TÊN có trong catalog."""

    skills: list[str] = Field(default_factory=list)
    agents: list[str] = Field(default_factory=list)
    mcp_servers: list[str] = Field(default_factory=list)


class CreateRunBody(BaseModel):
    repository_path: str
    base_branch: str
    spec_path: str
    run_title: str | None = None
    figma_url: str | None = None
    github_context_url: str | None = None
    additional_context_paths: list[str] = Field(default_factory=list)
    model_profile: str = "default"
    execution_budget: ExecutionBudgetBody = Field(default_factory=ExecutionBudgetBody)
    capabilities: CapabilitySelectionBody = Field(default_factory=CapabilitySelectionBody)
    require_commit_approval: bool = True
    allow_github_write: bool = False
    create_isolated_worktree: bool = True
    run_tests: bool = True
    test_command: str = ""

    def to_input(self) -> CreateRunInput:
        return CreateRunInput(
            repository_path=self.repository_path,
            base_branch=self.base_branch,
            spec_path=self.spec_path,
            run_title=self.run_title,
            figma_url=self.figma_url,
            github_context_url=self.github_context_url,
            additional_context_paths=tuple(self.additional_context_paths),
            model_profile=self.model_profile,
            max_coding_turns=self.execution_budget.max_coding_turns,
            max_repair_loops=self.execution_budget.max_repair_loops,
            max_runtime_minutes=self.execution_budget.max_runtime_minutes,
            max_subagents=self.execution_budget.max_subagents,
            max_model_budget_usd=self.execution_budget.max_model_budget_usd,
            skills=tuple(self.capabilities.skills),
            agents=tuple(self.capabilities.agents),
            mcp_servers=tuple(self.capabilities.mcp_servers),
            require_commit_approval=self.require_commit_approval,
            allow_github_write=self.allow_github_write,
            create_isolated_worktree=self.create_isolated_worktree,
            run_tests=self.run_tests,
            test_command=self.test_command,
        )


class ResolveApprovalBody(BaseModel):
    decision: str  # approve | reject
    feedback: str | None = None


class ResolveInputsBody(BaseModel):
    spec_path: str | None = None


class RunSummaryResponse(BaseModel):
    id: str
    run_title: str | None
    repository_path: str
    base_branch: str
    branch_name: str | None
    phase: str
    status: str
    model_profile: str
    error_code: str | None
    blocked_reason: str | None
    commit_sha: str | None
    pushed: bool
    pull_request_url: str | None
    created_at: str | None
    started_at: str | None
    completed_at: str | None

    @classmethod
    def from_domain(cls, run: ExecutionRun) -> RunSummaryResponse:
        return cls(
            id=run.id,
            run_title=run.run_title,
            repository_path=run.repository.path,
            base_branch=run.repository.base_branch,
            branch_name=run.branch_name,
            phase=run.phase.value,
            status=run.status.value,
            model_profile=run.model_profile,
            error_code=run.error_code,
            blocked_reason=run.blocked_reason,
            commit_sha=run.commit_sha,
            pushed=run.pushed,
            pull_request_url=run.pull_request_url,
            created_at=run.created_at.isoformat() if run.created_at else None,
            started_at=run.started_at.isoformat() if run.started_at else None,
            completed_at=run.completed_at.isoformat() if run.completed_at else None,
        )


class ApprovalResponse(BaseModel):
    id: str
    run_id: str
    action: str
    status: str
    request_payload: dict
    requested_at: str | None
    resolved_at: str | None
    resolution_feedback: str | None

    @classmethod
    def from_domain(cls, approval: ApprovalRequest) -> ApprovalResponse:
        return cls(
            id=approval.id,
            run_id=approval.run_id,
            action=approval.action.value,
            status=approval.status.value,
            request_payload=approval.request_payload,
            requested_at=(approval.requested_at.isoformat() if approval.requested_at else None),
            resolved_at=(approval.resolved_at.isoformat() if approval.resolved_at else None),
            resolution_feedback=approval.resolution_feedback,
        )


class AcceptanceItemResponse(BaseModel):
    acceptance_ref: str
    text: str
    implementation_status: str
    test_status: str
    review_status: str


class RunDetailResponse(BaseModel):
    run: RunSummaryResponse
    worktree_path: str | None
    spec_sha256: str
    figma_url: str | None
    github_context_url: str | None
    capabilities: CapabilitySelectionBody
    repair_loops_used: int
    verification_passed: bool
    plan_items: list[dict]
    acceptance: list[AcceptanceItemResponse]
    approvals: list[ApprovalResponse]
    last_sequence: int

    @classmethod
    def from_snapshot(cls, snap: RunSnapshot) -> RunDetailResponse:
        run = snap.run
        return cls(
            run=RunSummaryResponse.from_domain(run),
            worktree_path=run.worktree_path,
            spec_sha256=run.spec.sha256,
            figma_url=run.context.figma_url,
            github_context_url=run.context.github_context_url,
            capabilities=CapabilitySelectionBody(
                skills=list(run.context.capabilities.skills),
                agents=list(run.context.capabilities.agents),
                mcp_servers=list(run.context.capabilities.mcp_servers),
            ),
            repair_loops_used=run.repair_loops_used,
            verification_passed=run.verification_passed,
            plan_items=snap.plan_items,
            acceptance=[
                AcceptanceItemResponse(
                    acceptance_ref=a.acceptance_ref,
                    text=a.text,
                    implementation_status=a.implementation_status,
                    test_status=a.test_status,
                    review_status=a.review_status,
                )
                for a in snap.acceptance
            ],
            approvals=[ApprovalResponse.from_domain(a) for a in snap.approvals],
            last_sequence=snap.last_sequence,
        )


class ArtifactResponse(BaseModel):
    kind: str
    path: str
    relative_path: str
    size_bytes: int
    created_at: str

    @classmethod
    def from_domain(cls, artifact: RunArtifact) -> ArtifactResponse:
        return cls(
            kind=artifact.kind,
            path=artifact.path,
            relative_path=artifact.relative_path,
            size_bytes=artifact.size_bytes,
            created_at=artifact.created_at,
        )


class CodingSessionResponse(BaseModel):
    session_index: int
    provider: str
    is_repair: bool
    started_at: str
    completed_at: str | None
    success: bool | None
    turns: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    error: str | None

    @classmethod
    def from_domain(cls, record: CodingSessionRecord) -> CodingSessionResponse:
        return cls(
            session_index=record.session_index,
            provider=record.provider,
            is_repair=record.is_repair,
            started_at=record.started_at,
            completed_at=record.completed_at,
            success=record.success,
            turns=record.turns,
            input_tokens=record.input_tokens,
            output_tokens=record.output_tokens,
            cost_usd=record.cost_usd,
            error=record.error,
        )


class RunMetricsResponse(BaseModel):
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

    @classmethod
    def from_domain(cls, metrics: RunMetrics) -> RunMetricsResponse:
        return cls(**vars(metrics))


class RunComparisonResponse(BaseModel):
    a: RunMetricsResponse
    b: RunMetricsResponse


class RetentionBody(BaseModel):
    retention_days: int | None = None


class RetentionResponse(BaseModel):
    cutoff: str
    runs_purged: int
    events_archived: int
    archive_paths: list[str]

    @classmethod
    def from_domain(cls, report: RetentionReport) -> RetentionResponse:
        return cls(
            cutoff=report.cutoff,
            runs_purged=report.runs_purged,
            events_archived=report.events_archived,
            archive_paths=list(report.archive_paths),
        )


class CapabilityResponse(BaseModel):
    kind: str
    name: str
    description: str
    requires_env: list[str]
    env_ready: bool

    @classmethod
    def from_domain(cls, info: CapabilityInfo, env_ready: bool) -> CapabilityResponse:
        return cls(
            kind=info.kind,
            name=info.name,
            description=info.description,
            requires_env=list(info.requires_env),
            env_ready=env_ready,
        )


class InstallCapabilityBody(BaseModel):
    """Upload skill/agent: nội dung base64 để không cần thêm dependency multipart."""

    kind: str = "skill"  # skill | agent
    filename: str
    content_base64: str
    overwrite: bool = False


class SpecSummaryResponse(BaseModel):
    path: str
    filename: str
    title: str
    acceptance_count: int
    ready: bool

    @classmethod
    def from_domain(cls, spec: SpecSummary) -> SpecSummaryResponse:
        return cls(
            path=spec.path,
            filename=spec.filename,
            title=spec.title,
            acceptance_count=spec.acceptance_count,
            ready=spec.ready,
        )


class DefaultsResponse(BaseModel):
    """Giá trị dựng sẵn cho form New Run — human chỉ cần chọn spec + gõ intent."""

    repository_path: str
    base_branch: str
    specs: list[SpecSummaryResponse]


class RecentEventResponse(BaseModel):
    run_id: str
    run_title: str | None
    sequence: int
    timestamp: str
    type: str
    actor_id: str
    payload: dict


class UsageTotalsResponse(BaseModel):
    input_tokens: int
    output_tokens: int
    cost_usd: float
    coding_sessions: int


class OverviewResponse(BaseModel):
    """Dashboard: trạng thái tổng + trace gần nhất xuyên mọi run."""

    total: int
    running: int
    awaiting_approval: int
    blocked: int
    completed: int
    failed: int
    usage: UsageTotalsResponse
    recent_events: list[RecentEventResponse]

    @classmethod
    def from_domain(cls, overview: RunOverview) -> OverviewResponse:
        return cls(
            total=overview.total,
            running=overview.running,
            awaiting_approval=overview.awaiting_approval,
            blocked=overview.blocked,
            completed=overview.completed,
            failed=overview.failed,
            usage=UsageTotalsResponse(
                input_tokens=overview.usage.input_tokens,
                output_tokens=overview.usage.output_tokens,
                cost_usd=overview.usage.cost_usd,
                coding_sessions=overview.usage.coding_sessions,
            ),
            recent_events=[
                RecentEventResponse(
                    run_id=e.run_id,
                    run_title=e.run_title,
                    sequence=e.sequence,
                    timestamp=e.timestamp,
                    type=e.type,
                    actor_id=e.actor_id,
                    payload=e.payload,
                )
                for e in overview.recent_events
            ],
        )


class DiffResponse(BaseModel):
    files: list[dict]
    additions: int
    deletions: int
    text: str
