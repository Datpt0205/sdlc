"""Planning context — ExecutionPlan / PlanItem.

Không gắn với Deep Agents TODO object: orchestrator adapter map TODO của nó
sang các khái niệm này (ADR-001). Mỗi PlanItem trace về acceptance criteria
qua acceptance_refs (PLAN.md §11.5).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class PlanItemStatus(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class PlanningError(Exception):
    pass


@dataclass
class PlanItem:
    id: str
    title: str
    acceptance_refs: tuple[str, ...] = ()
    status: PlanItemStatus = PlanItemStatus.PENDING


@dataclass
class ExecutionPlan:
    run_id: str
    items: list[PlanItem] = field(default_factory=list)

    def item(self, item_id: str) -> PlanItem:
        for it in self.items:
            if it.id == item_id:
                return it
        raise PlanningError(f"Plan item not found: {item_id}")

    def start_item(self, item_id: str) -> PlanItem:
        it = self.item(item_id)
        if it.status is not PlanItemStatus.PENDING:
            raise PlanningError(f"Cannot start item in status {it.status.value}")
        it.status = PlanItemStatus.IN_PROGRESS
        return it

    def complete_item(self, item_id: str) -> PlanItem:
        it = self.item(item_id)
        if it.status is not PlanItemStatus.IN_PROGRESS:
            raise PlanningError(f"Cannot complete item in status {it.status.value}")
        it.status = PlanItemStatus.COMPLETED
        return it

    def fail_item(self, item_id: str) -> PlanItem:
        it = self.item(item_id)
        it.status = PlanItemStatus.FAILED
        return it

    @property
    def done(self) -> bool:
        return all(
            it.status in (PlanItemStatus.COMPLETED, PlanItemStatus.SKIPPED) for it in self.items
        )

    def acceptance_coverage(self) -> dict[str, list[str]]:
        """acceptance_ref -> list plan item ids đang cover nó."""
        cov: dict[str, list[str]] = {}
        for it in self.items:
            for ref in it.acceptance_refs:
                cov.setdefault(ref, []).append(it.id)
        return cov
