"""Query use cases — snapshot cho UI (read model từ state + events)."""

from __future__ import annotations

from dataclasses import dataclass, field

from agentic_platform.application.dto import (
    CodingSessionRecord,
    DiffView,
    RecentEvent,
    RunArtifact,
    RunMetrics,
    RunOverview,
)
from agentic_platform.application.events import EventType, RunEvent
from agentic_platform.application.ports import (
    AcceptanceRepository,
    ApprovalRepository,
    ArtifactRepository,
    ClockPort,
    CodingSessionRepository,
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
        clock: ClockPort | None = None,
        artifacts: ArtifactRepository | None = None,
        coding_sessions: CodingSessionRepository | None = None,
    ) -> None:
        self._runs = runs
        self._events = events
        self._approvals = approvals
        self._acceptance = acceptance
        self._git = git
        self._clock = clock
        self._artifacts = artifacts
        self._coding_sessions = coding_sessions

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

    # ── Artifacts (PLAN.md §26 GET /runs/{id}/artifacts) ──────────────

    def list_artifacts(self, run_id: str) -> list[RunArtifact]:
        self._runs.get(run_id)  # raises NotFound nếu run không tồn tại
        if self._artifacts is None:
            return []
        return self._artifacts.list_for_run(run_id)

    def list_coding_sessions(self, run_id: str) -> list[CodingSessionRecord]:
        self._runs.get(run_id)
        if self._coding_sessions is None:
            return []
        return self._coding_sessions.list_for_run(run_id)

    # ── Metrics (PLAN.md §40 Phase 6) ─────────────────────────────────

    def get_metrics(self, run_id: str) -> RunMetrics:
        """Metrics tính từ run state + event log — UI không tự chế số."""
        run = self._runs.get(run_id)
        events = self._events.list_events(run_id)
        acceptance = self._acceptance.list_for_run(run_id)

        counts: dict[str, int] = {}
        for ev in events:
            counts[ev.type] = counts.get(ev.type, 0) + 1

        input_tokens = output_tokens = coding_turns = 0
        cache_read = cache_creation = 0
        cost_usd = 0.0
        for ev in events:
            if ev.type != EventType.CODING_USAGE:
                continue
            input_tokens += int(ev.payload.get("input_tokens") or 0)
            output_tokens += int(ev.payload.get("output_tokens") or 0)
            cache_read += int(ev.payload.get("cache_read_tokens") or 0)
            cache_creation += int(ev.payload.get("cache_creation_tokens") or 0)
            coding_turns += int(ev.payload.get("turns") or 0)
            cost_usd += float(ev.payload.get("cost_usd") or 0.0)

        files_changed = 0
        for ev in reversed(events):
            if ev.type == EventType.GIT_DIFF_UPDATED:
                files_changed = len(ev.payload.get("files") or [])
                break

        plan_event = self._events.latest_of_type(run_id, EventType.PLAN_CREATED)
        main_agent_tasks = len(plan_event.payload.get("items", [])) if plan_event else 0

        end = run.completed_at
        if end is None and self._clock is not None and run.started_at is not None:
            end = self._clock.now()
        duration = (
            (end - run.started_at).total_seconds()
            if (end is not None and run.started_at is not None)
            else None
        )

        return RunMetrics(
            run_id=run.id,
            run_title=run.run_title,
            status=run.status.value,
            phase=run.phase.value,
            duration_seconds=duration,
            main_agent_tasks=main_agent_tasks,
            subagent_runs=(
                counts.get(EventType.SUBAGENT_STARTED, 0)
                + counts.get(EventType.CODING_SUBAGENT_STARTED, 0)
            ),
            coding_sessions=counts.get(EventType.CODING_SESSION_STARTED, 0),
            coding_turns=coding_turns,
            tool_calls=(
                counts.get(EventType.TOOL_STARTED, 0) + counts.get(EventType.CODING_TOOL_STARTED, 0)
            ),
            mcp_calls=counts.get(EventType.MCP_TOOL_STARTED, 0),
            files_changed=files_changed,
            tests_run=(
                counts.get(EventType.TEST_COMPLETED, 0) + counts.get(EventType.TEST_FAILED, 0)
            ),
            tests_passed=counts.get(EventType.TEST_COMPLETED, 0),
            repair_loops=run.repair_loops_used,
            acceptance_total=len(acceptance),
            acceptance_covered=sum(1 for a in acceptance if a.test_status == "tested"),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_tokens=cache_read,
            cache_creation_tokens=cache_creation,
            cost_usd=round(cost_usd, 6),
            events_total=len(events),
        )

    def compare(self, run_id_a: str, run_id_b: str) -> tuple[RunMetrics, RunMetrics]:
        """Run comparison (PLAN.md §40 Phase 6) — hai metrics cùng định nghĩa."""
        return self.get_metrics(run_id_a), self.get_metrics(run_id_b)

    # ── Dashboard overview ────────────────────────────────────────────

    def get_overview(self, recent_limit: int = 20) -> RunOverview:
        """Trạng thái tổng + trace gần nhất — mọi số đều đếm từ dữ liệu thật."""
        runs = self._runs.list_all()
        titles = {r.id: r.run_title for r in runs}
        by_status: dict[str, int] = {}
        for run in runs:
            key = run.status.value
            by_status[key] = by_status.get(key, 0) + 1

        recent = [
            RecentEvent(
                run_id=e.run_id,
                run_title=titles.get(e.run_id),
                sequence=e.sequence,
                timestamp=e.timestamp,
                type=e.type,
                actor_id=e.actor_id,
                payload=e.payload,
            )
            for e in self._events.list_recent(recent_limit)
        ]
        return RunOverview(
            total=len(runs),
            running=by_status.get("RUNNING", 0) + by_status.get("PENDING", 0),
            awaiting_approval=by_status.get("AWAITING_APPROVAL", 0),
            blocked=by_status.get("BLOCKED", 0),
            completed=by_status.get("COMPLETED", 0),
            failed=by_status.get("FAILED", 0) + by_status.get("CANCELLED", 0),
            usage=self._events.usage_totals(),
            recent_events=tuple(recent),
        )
