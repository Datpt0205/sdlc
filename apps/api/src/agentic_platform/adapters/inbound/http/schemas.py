"""Pydantic schemas cho HTTP boundary — map DTO/domain ↔ JSON."""

from __future__ import annotations

from pydantic import BaseModel, Field

from agentic_platform.application.dto import CreateRunInput
from agentic_platform.application.use_cases.queries import RunSnapshot
from agentic_platform.domain.approval.approval import ApprovalRequest
from agentic_platform.domain.execution.run import ExecutionRun


class ExecutionBudgetBody(BaseModel):
    max_coding_turns: int = 40
    max_repair_loops: int = 2
    max_runtime_minutes: int = 30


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
    require_commit_approval: bool = True
    allow_github_write: bool = False
    create_isolated_worktree: bool = True
    run_tests: bool = True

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
            require_commit_approval=self.require_commit_approval,
            allow_github_write=self.allow_github_write,
            create_isolated_worktree=self.create_isolated_worktree,
            run_tests=self.run_tests,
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


class DiffResponse(BaseModel):
    files: list[dict]
    additions: int
    deletions: int
    text: str
