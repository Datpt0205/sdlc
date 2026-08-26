"""ExecutionRun aggregate — process owner state của một agentic coding run.

Business rules (PLAN.md §20.1, §24):
- Run phải có repository + spec reference.
- Không vào COMMITTING khi approval chưa granted (nếu policy yêu cầu).
- Không COMPLETED khi verification chưa pass.
- Terminal run (COMPLETED/FAILED/CANCELLED) immutable.
- Repair loop bounded theo ExecutionBudget.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from .errors import (
    ApprovalRequiredError,
    ExternalWriteNotAllowedError,
    InvalidTransitionError,
    ModelBudgetExceededError,
    PullRequestRequiresPushError,
    PushRequiresCommitError,
    RepairBudgetExceededError,
    RunImmutableError,
    SubagentBudgetExceededError,
    VerificationRequiredError,
)
from .values import (
    LEGAL_TRANSITIONS,
    TERMINAL_PHASES,
    ExecutionBudget,
    RepositoryLocation,
    RunContext,
    RunOptions,
    RunPhase,
    RunStatus,
    SpecReference,
    status_of,
)


@dataclass
class ExecutionRun:
    id: str
    repository: RepositoryLocation
    spec: SpecReference
    context: RunContext = field(default_factory=RunContext)
    options: RunOptions = field(default_factory=RunOptions)
    budget: ExecutionBudget = field(default_factory=ExecutionBudget)
    run_title: str | None = None
    model_profile: str = "default"

    phase: RunPhase = RunPhase.CREATED
    worktree_path: str | None = None
    branch_name: str | None = None
    error_code: str | None = None
    blocked_reason: str | None = None
    repair_loops_used: int = 0
    verification_passed: bool = False
    approval_granted: bool = False
    commit_sha: str | None = None
    pushed: bool = False
    pull_request_url: str | None = None
    subagents_used: int = 0
    model_cost_usd: float = 0.0

    created_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None

    # ── State machine ────────────────────────────────────────────────

    @property
    def status(self) -> RunStatus:
        return status_of(self.phase)

    @property
    def is_terminal(self) -> bool:
        return self.phase in TERMINAL_PHASES

    def transition_to(self, target: RunPhase, now: datetime) -> None:
        if self.is_terminal:
            raise RunImmutableError(self.phase.value)
        if target not in LEGAL_TRANSITIONS[self.phase]:
            raise InvalidTransitionError(self.phase.value, target.value)

        if target is RunPhase.COMMITTING:
            if self.options.require_commit_approval and not self.approval_granted:
                raise ApprovalRequiredError()
            if not self.verification_passed:
                raise VerificationRequiredError(target.value)
        if target is RunPhase.COMPLETED and not self.verification_passed:
            raise VerificationRequiredError(target.value)
        if target is RunPhase.REPAIRING:
            if self.repair_loops_used >= self.budget.max_repair_loops:
                raise RepairBudgetExceededError(
                    self.repair_loops_used, self.budget.max_repair_loops
                )
            self.repair_loops_used += 1
            # vòng repair mới ⇒ evidence verify cũ không còn giá trị
            self.verification_passed = False
            self.approval_granted = False

        if self.phase is RunPhase.CREATED and target is RunPhase.PREFLIGHT:
            self.started_at = now
        if target in TERMINAL_PHASES:
            self.completed_at = now
        if target is not RunPhase.BLOCKED:
            self.blocked_reason = None

        self.phase = target

    # ── Domain operations ────────────────────────────────────────────

    def block(self, reason: str, now: datetime) -> None:
        self.transition_to(RunPhase.BLOCKED, now)
        self.blocked_reason = reason

    def fail(self, error_code: str, now: datetime) -> None:
        self.transition_to(RunPhase.FAILED, now)
        self.error_code = error_code

    def cancel(self, now: datetime) -> None:
        self.transition_to(RunPhase.CANCELLED, now)

    def attach_workspace(self, worktree_path: str, branch_name: str) -> None:
        self.worktree_path = worktree_path
        self.branch_name = branch_name

    def record_verification(self, passed: bool) -> None:
        self.verification_passed = passed

    def grant_approval(self) -> None:
        if self.phase is not RunPhase.AWAITING_APPROVAL:
            raise InvalidTransitionError(self.phase.value, "grant_approval")
        self.approval_granted = True

    def record_commit(self, sha: str) -> None:
        self.commit_sha = sha

    # ── External write (ADR-008): chỉ sau commit, chỉ khi human bật ─────

    def record_push(self) -> None:
        if not self.options.allow_github_write:
            raise ExternalWriteNotAllowedError()
        if not self.commit_sha:
            raise PushRequiresCommitError()
        self.pushed = True

    def record_pull_request(self, url: str) -> None:
        if not self.options.allow_github_write:
            raise ExternalWriteNotAllowedError()
        if not self.pushed:
            raise PullRequestRequiresPushError()
        self.pull_request_url = url

    # ── Budget invariants (PLAN.md §37) ────────────────────────────────

    def record_subagent(self) -> None:
        """Đếm subagent; vượt budget ⇒ dừng, không để fan-out vô hạn."""
        self.subagents_used += 1
        if self.subagents_used > self.budget.max_subagents:
            raise SubagentBudgetExceededError(self.subagents_used, self.budget.max_subagents)

    def record_model_cost(self, usd: float) -> None:
        """Cộng dồn chi phí model đã quan sát được; vượt budget ⇒ dừng run."""
        if usd <= 0:
            return
        self.model_cost_usd += usd
        limit = self.budget.max_model_budget_usd
        if limit is not None and self.model_cost_usd > limit:
            raise ModelBudgetExceededError(self.model_cost_usd, limit)
