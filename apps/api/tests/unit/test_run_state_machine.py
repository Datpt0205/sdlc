"""Domain unit tests — ExecutionRun state machine. Không LLM, không I/O."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from agentic_platform.domain.execution.errors import (
    ApprovalRequiredError,
    InvalidTransitionError,
    RepairBudgetExceededError,
    RunImmutableError,
    VerificationRequiredError,
)
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    ExecutionBudget,
    RepositoryLocation,
    RunPhase,
    RunStatus,
    SpecReference,
)

NOW = datetime(2026, 8, 19, tzinfo=UTC)

HAPPY_PATH = [
    RunPhase.PREFLIGHT,
    RunPhase.INPUT_VALIDATING,
    RunPhase.INPUT_READY,
    RunPhase.CONTEXT_GATHERING,
    RunPhase.PLANNING,
    RunPhase.PLAN_READY,
    RunPhase.CODING,
    RunPhase.VERIFYING,
    RunPhase.REVIEWING,
    RunPhase.AWAITING_APPROVAL,
]


def make_run(**kwargs) -> ExecutionRun:
    return ExecutionRun(
        id="run-1",
        repository=RepositoryLocation(path="C:/repo", base_branch="main"),
        spec=SpecReference(original_path="C:/spec.md", artifact_path="C:/run/spec.md", sha256="x"),
        **kwargs,
    )


def advance(run: ExecutionRun, *phases: RunPhase) -> None:
    for phase in phases:
        run.transition_to(phase, NOW)


def test_happy_path_to_completed() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.record_verification(True)
    run.grant_approval()
    advance(run, RunPhase.COMMITTING, RunPhase.COMPLETED)
    assert run.phase is RunPhase.COMPLETED
    assert run.status is RunStatus.COMPLETED
    assert run.completed_at == NOW


def test_illegal_transition_rejected() -> None:
    run = make_run()
    with pytest.raises(InvalidTransitionError):
        run.transition_to(RunPhase.CODING, NOW)


def test_cannot_commit_without_approval() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.record_verification(True)
    with pytest.raises(ApprovalRequiredError):
        run.transition_to(RunPhase.COMMITTING, NOW)


def test_cannot_commit_without_verification() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.grant_approval()
    with pytest.raises(VerificationRequiredError):
        run.transition_to(RunPhase.COMMITTING, NOW)


def test_approval_not_required_when_policy_disabled() -> None:
    from agentic_platform.domain.execution.values import RunOptions

    run = make_run(options=RunOptions(require_commit_approval=False))
    advance(run, *HAPPY_PATH)
    run.record_verification(True)
    run.transition_to(RunPhase.COMMITTING, NOW)
    assert run.phase is RunPhase.COMMITTING


def test_grant_approval_only_in_awaiting_approval() -> None:
    run = make_run()
    with pytest.raises(InvalidTransitionError):
        run.grant_approval()


def test_completed_run_is_immutable() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.record_verification(True)
    run.grant_approval()
    advance(run, RunPhase.COMMITTING, RunPhase.COMPLETED)
    with pytest.raises(RunImmutableError):
        run.transition_to(RunPhase.CODING, NOW)


def test_repair_loop_bounded_by_budget() -> None:
    run = make_run(budget=ExecutionBudget(max_repair_loops=1))
    advance(run, *HAPPY_PATH[:8])  # đến VERIFYING
    advance(run, RunPhase.REPAIRING, RunPhase.CODING, RunPhase.VERIFYING)
    with pytest.raises(RepairBudgetExceededError):
        run.transition_to(RunPhase.REPAIRING, NOW)
    assert run.repair_loops_used == 1


def test_repair_resets_verification_and_approval() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.record_verification(True)
    run.transition_to(RunPhase.REPAIRING, NOW)
    assert run.verification_passed is False
    assert run.approval_granted is False


def test_blocked_can_resume_and_clears_reason() -> None:
    run = make_run()
    advance(run, RunPhase.PREFLIGHT, RunPhase.INPUT_VALIDATING)
    run.block("input_not_implementation_ready", NOW)
    assert run.status is RunStatus.BLOCKED
    assert run.blocked_reason == "input_not_implementation_ready"
    run.transition_to(RunPhase.INPUT_VALIDATING, NOW)
    assert run.blocked_reason is None


def test_blocked_cannot_resume_to_committing() -> None:
    run = make_run()
    advance(run, RunPhase.PREFLIGHT)
    run.block("x", NOW)
    with pytest.raises(InvalidTransitionError):
        run.transition_to(RunPhase.COMMITTING, NOW)


def test_fail_records_error_code() -> None:
    run = make_run()
    advance(run, RunPhase.PREFLIGHT)
    run.fail("WORKTREE_ERROR", NOW)
    assert run.phase is RunPhase.FAILED
    assert run.error_code == "WORKTREE_ERROR"


def test_cancel_from_awaiting_approval() -> None:
    run = make_run()
    advance(run, *HAPPY_PATH)
    run.cancel(NOW)
    assert run.status is RunStatus.CANCELLED


def test_started_at_set_on_preflight() -> None:
    run = make_run()
    assert run.started_at is None
    run.transition_to(RunPhase.PREFLIGHT, NOW)
    assert run.started_at == NOW
