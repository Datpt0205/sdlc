"""Query use cases — snapshot cho UI (read model từ state + events)."""

from __future__ import annotations

from dataclasses import dataclass, field

from agentic_platform.application.dto import DiffView
from agentic_platform.application.events import EventType, RunEvent
from agentic_platform.application.ports import (
    AcceptanceRepository,
    ApprovalRepository,
    EventRepository,
    GitPort,
    RunRepository,
)
from agentic_platform.domain.approval.approval import ApprovalRequest
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.workspace.workspace import AcceptanceItem


@dataclass(frozen=True)
class RunSnapshot:
    run: ExecutionRun
    plan_items: list[dict] = field(default_factory=list)
    acceptance: list[AcceptanceItem] = field(default_factory=list)
    approvals: list[ApprovalRequest] = field(default_factory=list)
    last_sequence: int = 0


class RunQueries:
    def __init__(
        self,
        runs: RunRepository,
        events: EventRepository,
        approvals: ApprovalRepository,
        acceptance: AcceptanceRepository,
        git: GitPort,
    ) -> None:
        self._runs = runs
        self._events = events
        self._approvals = approvals
        self._acceptance = acceptance
        self._git = git

    def list_runs(self) -> list[ExecutionRun]:
        return self._runs.list_all()

    def get_snapshot(self, run_id: str) -> RunSnapshot:
        run = self._runs.get(run_id)
        plan_event = self._events.latest_of_type(run_id, EventType.PLAN_UPDATED)
        if plan_event is None:
            plan_event = self._events.latest_of_type(run_id, EventType.PLAN_CREATED)
        plan_items = list(plan_event.payload.get("items", [])) if plan_event else []
        all_events = self._events.list_events(run_id)
        last_sequence = all_events[-1].sequence if all_events else 0
        return RunSnapshot(
            run=run,
            plan_items=plan_items,
            acceptance=self._acceptance.list_for_run(run_id),
            approvals=self._approvals.list_for_run(run_id),
            last_sequence=last_sequence,
        )

    def list_events(
        self, run_id: str, after_sequence: int = 0, limit: int | None = None
    ) -> list[RunEvent]:
        self._runs.get(run_id)  # raises NotFound nếu run không tồn tại
        return self._events.list_events(run_id, after_sequence, limit)

    def get_diff(self, run_id: str) -> DiffView:
        run = self._runs.get(run_id)
        target = run.worktree_path or run.repository.path
        changes = self._git.diff_stats(target)
        text = self._git.diff_text(target)
        return DiffView(
            files=tuple(
                {"path": f.path, "change_type": f.change_type.value} for f in changes.files
            ),
            additions=changes.additions,
            deletions=changes.deletions,
            text=text,
        )
