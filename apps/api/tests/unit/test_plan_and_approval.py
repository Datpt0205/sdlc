from __future__ import annotations

from datetime import UTC, datetime

import pytest

from agentic_platform.domain.approval.approval import (
    ApprovalAction,
    ApprovalAlreadyResolvedError,
    ApprovalRequest,
    ApprovalStatus,
)
from agentic_platform.domain.planning.plan import (
    ExecutionPlan,
    PlanItem,
    PlanItemStatus,
    PlanningError,
)

NOW = datetime(2026, 8, 19, tzinfo=UTC)


def make_plan() -> ExecutionPlan:
    return ExecutionPlan(
        run_id="r1",
        items=[
            PlanItem(id="T-01", title="a", acceptance_refs=("AC-01",)),
            PlanItem(id="T-02", title="b", acceptance_refs=("AC-01", "AC-02")),
        ],
    )


def test_plan_item_lifecycle() -> None:
    plan = make_plan()
    plan.start_item("T-01")
    assert plan.item("T-01").status is PlanItemStatus.IN_PROGRESS
    plan.complete_item("T-01")
    assert plan.item("T-01").status is PlanItemStatus.COMPLETED
    assert not plan.done  # T-02 còn pending


def test_cannot_complete_unstarted_item() -> None:
    plan = make_plan()
    with pytest.raises(PlanningError):
        plan.complete_item("T-02")


def test_acceptance_coverage_maps_refs_to_items() -> None:
    cov = make_plan().acceptance_coverage()
    assert cov["AC-01"] == ["T-01", "T-02"]
    assert cov["AC-02"] == ["T-02"]


def test_approval_approve_and_reject_once() -> None:
    approval = ApprovalRequest(run_id="r1", action=ApprovalAction.COMMIT)
    approval.approve(NOW, "ok")
    assert approval.status is ApprovalStatus.APPROVED
    assert approval.resolved_at == NOW
    with pytest.raises(ApprovalAlreadyResolvedError):
        approval.reject(NOW, "too late")
