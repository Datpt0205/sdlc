"""Unit — RunMetrics derive từ event log + retention archive-then-purge."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from agentic_platform.application.errors import InvalidInputError
from agentic_platform.application.events import EventType, RunEvent
from agentic_platform.application.use_cases.maintenance import RetentionCleanupUseCase
from agentic_platform.application.use_cases.queries import RunQueries
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    RepositoryLocation,
    RunPhase,
    SpecReference,
)
from agentic_platform.domain.workspace.workspace import AcceptanceItem

NOW = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)


class FakeClock:
    def now(self) -> datetime:
        return NOW


class InMemoryRuns:
    def __init__(self, runs: list[ExecutionRun]) -> None:
        self.data = {r.id: r for r in runs}

    def add(self, run: ExecutionRun) -> None:
        self.data[run.id] = run

    def get(self, run_id: str) -> ExecutionRun:
        return self.data[run_id]

    def save(self, run: ExecutionRun) -> None:
        self.data[run.id] = run

    def list_all(self):
        return list(self.data.values())


class InMemoryEvents:
    def __init__(self, events: list[RunEvent]) -> None:
        self.events = events

    def append(self, event: RunEvent) -> RunEvent:
        self.events.append(event)
        return event

    def list_events(self, run_id: str, after_sequence: int = 0, limit: int | None = None):
        return [e for e in self.events if e.run_id == run_id and e.sequence > after_sequence]

    def latest_of_type(self, run_id: str, event_type: str):
        matches = [e for e in self.events if e.run_id == run_id and e.type == event_type]
        return matches[-1] if matches else None

    def list_recent(self, limit: int = 20):
        return list(reversed(self.events))[:limit]

    def usage_totals(self):
        from agentic_platform.application.dto import UsageTotals

        usage = [e for e in self.events if e.type == EventType.CODING_USAGE]
        return UsageTotals(
            input_tokens=sum(int(e.payload.get("input_tokens") or 0) for e in usage),
            output_tokens=sum(int(e.payload.get("output_tokens") or 0) for e in usage),
            cost_usd=round(sum(float(e.payload.get("cost_usd") or 0.0) for e in usage), 6),
            coding_sessions=len(usage),
        )


class InMemoryApprovals:
    def add(self, approval) -> None: ...
    def get(self, approval_id: str): ...
    def save(self, approval) -> None: ...

    def list_for_run(self, run_id: str):
        return []


class InMemoryAcceptance:
    def __init__(self, items: list[AcceptanceItem]) -> None:
        self.items = items

    def replace_for_run(self, run_id: str, items) -> None:
        self.items = list(items)

    def list_for_run(self, run_id: str):
        return self.items

    def update_statuses(self, run_id: str, **kwargs) -> None: ...


class StubGit:
    def validate_repository(self, path: str, base_branch: str) -> None: ...
    def create_worktree(self, repo_path: str, base_branch: str, run_id: str): ...
    def diff_stats(self, worktree_path: str): ...
    def diff_text(self, worktree_path: str) -> str:
        return ""

    def commit_all(self, worktree_path: str, message: str) -> str:
        return ""

    def remove_worktree(self, repo_path: str, worktree_path: str) -> None: ...
    def remote_url(self, worktree_path: str, remote: str = "origin") -> str | None:
        return None

    def push_branch(self, worktree_path: str, branch: str, remote: str = "origin") -> None: ...


def _event(seq: int, type_: str, payload: dict | None = None) -> RunEvent:
    return RunEvent(run_id="run-1", type=type_, sequence=seq, payload=payload or {})


def _run(**kwargs) -> ExecutionRun:
    defaults = dict(
        id="run-1",
        repository=RepositoryLocation("C:/repo", "main"),
        spec=SpecReference("C:/spec.md", "/data/spec.md", "hash"),
        phase=RunPhase.COMPLETED,
        started_at=NOW - timedelta(minutes=4),
        completed_at=NOW - timedelta(minutes=1),
        repair_loops_used=1,
        verification_passed=True,
    )
    defaults.update(kwargs)
    return ExecutionRun(**defaults)


def _queries(events: list[RunEvent], acceptance: list[AcceptanceItem] | None = None) -> RunQueries:
    return RunQueries(
        runs=InMemoryRuns([_run()]),
        events=InMemoryEvents(events),
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance(acceptance or []),
        git=StubGit(),
        clock=FakeClock(),
    )


# ── Metrics ──────────────────────────────────────────────────────────


def test_metrics_aggregate_from_event_log() -> None:
    events = [
        _event(1, EventType.PLAN_CREATED, {"items": [{"id": "T-01"}, {"id": "T-02"}]}),
        _event(2, EventType.CODING_SESSION_STARTED),
        _event(3, EventType.CODING_TOOL_STARTED, {"tool": "Edit"}),
        _event(4, EventType.CODING_TOOL_STARTED, {"tool": "Bash"}),
        _event(5, EventType.CODING_SUBAGENT_STARTED, {"description": "explore"}),
        _event(6, EventType.MCP_TOOL_STARTED, {"server": "github"}),
        _event(7, EventType.GIT_DIFF_UPDATED, {"files": [{"path": "a.py"}, {"path": "b.py"}]}),
        _event(8, EventType.TEST_FAILED, {"passed": False}),
        _event(9, EventType.TEST_COMPLETED, {"passed": True}),
        _event(
            10,
            EventType.CODING_USAGE,
            {"input_tokens": 100, "output_tokens": 50, "turns": 6, "cost_usd": 0.4},
        ),
        _event(
            11,
            EventType.CODING_USAGE,
            {"input_tokens": 20, "output_tokens": 10, "turns": 2, "cost_usd": 0.1},
        ),
    ]
    acceptance = [
        AcceptanceItem(run_id="run-1", acceptance_ref="AC-01", text="a", test_status="tested"),
        AcceptanceItem(run_id="run-1", acceptance_ref="AC-02", text="b"),
    ]
    m = _queries(events, acceptance).get_metrics("run-1")

    assert m.main_agent_tasks == 2
    assert m.coding_sessions == 1
    assert m.tool_calls == 2
    assert m.subagent_runs == 1
    assert m.mcp_calls == 1
    assert m.files_changed == 2
    assert m.tests_run == 2
    assert m.tests_passed == 1
    assert m.repair_loops == 1
    assert m.coding_turns == 8
    assert m.input_tokens == 120
    assert m.output_tokens == 60
    assert m.cost_usd == pytest.approx(0.5)
    assert m.acceptance_total == 2
    assert m.acceptance_covered == 1
    assert m.duration_seconds == pytest.approx(180.0)
    assert m.events_total == len(events)


def test_metrics_empty_run_is_all_zero_not_invented() -> None:
    m = _queries([]).get_metrics("run-1")
    assert (m.tool_calls, m.coding_turns, m.cost_usd, m.files_changed) == (0, 0, 0.0, 0)


def test_compare_returns_metrics_for_both_runs() -> None:
    queries = _queries([_event(1, EventType.CODING_SESSION_STARTED)])
    a, b = queries.compare("run-1", "run-1")
    assert a.coding_sessions == b.coding_sessions == 1


# ── Retention ────────────────────────────────────────────────────────


class FakeMaintenance:
    def __init__(self, run_ids: list[str]) -> None:
        self.run_ids = run_ids
        self.purged: list[str] = []
        self.cutoffs: list[str] = []

    def list_terminal_runs_before(self, cutoff_iso: str) -> list[str]:
        self.cutoffs.append(cutoff_iso)
        return self.run_ids

    def purge_run(self, run_id: str) -> int:
        self.purged.append(run_id)
        return 2


class FakeWorkspace:
    def __init__(self) -> None:
        self.archives: dict[str, str] = {}

    def ingest_spec(self, run_id: str, spec_path: str): ...
    def read_spec(self, run_id: str) -> str:
        return ""

    def write_artifact(self, run_id: str, relative_path: str, content: str) -> str:
        return relative_path

    def copy_artifact(self, run_id: str, relative_path: str, source_path: str) -> str:
        return relative_path

    def write_archive(self, relative_path: str, content: str) -> str:
        self.archives[relative_path] = content
        return f"/data/archive/{relative_path}"


def _retention(run_ids: list[str], events: list[RunEvent], days: int = 30):
    maintenance = FakeMaintenance(run_ids)
    workspace = FakeWorkspace()
    use_case = RetentionCleanupUseCase(
        maintenance=maintenance,
        events=InMemoryEvents(events),
        workspace=workspace,
        clock=FakeClock(),
        default_retention_days=days,
    )
    return use_case, maintenance, workspace


def test_retention_archives_before_purging() -> None:
    events = [_event(1, EventType.RUN_STARTED), _event(2, EventType.RUN_COMPLETED)]
    use_case, maintenance, workspace = _retention(["run-1"], events)
    report = use_case.execute()

    assert report.runs_purged == 1
    assert report.events_archived == 2
    assert maintenance.purged == ["run-1"]
    archived = workspace.archives["run-1.jsonl"].splitlines()
    assert len(archived) == 2, "toàn bộ event phải nằm trong archive trước khi purge"
    assert EventType.RUN_COMPLETED in archived[1]


def test_retention_off_by_default_refuses_to_purge() -> None:
    use_case, maintenance, _ = _retention(["run-1"], [], days=0)
    with pytest.raises(InvalidInputError):
        use_case.execute()
    assert maintenance.purged == [], "retention tắt thì không được xoá gì"


def test_retention_cutoff_respects_days() -> None:
    use_case, maintenance, _ = _retention([], [], days=30)
    use_case.execute(retention_days=7)
    assert maintenance.cutoffs == [(NOW - timedelta(days=7)).isoformat()]


# ── Dashboard overview ───────────────────────────────────────────────


def test_overview_counts_runs_by_status_and_sums_usage() -> None:
    events = [
        _event(1, EventType.RUN_STARTED),
        _event(
            2, EventType.CODING_USAGE, {"input_tokens": 40, "output_tokens": 10, "cost_usd": 0.2}
        ),
        _event(
            3, EventType.CODING_USAGE, {"input_tokens": 60, "output_tokens": 20, "cost_usd": 0.3}
        ),
        _event(4, EventType.RUN_COMPLETED),
    ]
    overview = _queries(events).get_overview()

    assert overview.total == 1
    assert overview.completed == 1
    assert overview.running == 0
    assert overview.usage.input_tokens == 100
    assert overview.usage.output_tokens == 30
    assert overview.usage.cost_usd == pytest.approx(0.5)
    assert overview.usage.coding_sessions == 2


def test_overview_recent_events_newest_first_with_run_title() -> None:
    events = [_event(i, EventType.RUN_PHASE_CHANGED, {"phase": f"P{i}"}) for i in range(1, 6)]
    overview = _queries(events).get_overview(recent_limit=3)

    assert [e.sequence for e in overview.recent_events] == [5, 4, 3]
    assert all(e.run_id == "run-1" for e in overview.recent_events)


def test_overview_on_empty_system_is_zeros() -> None:
    queries = RunQueries(
        runs=InMemoryRuns([]),
        events=InMemoryEvents([]),
        approvals=InMemoryApprovals(),
        acceptance=InMemoryAcceptance([]),
        git=StubGit(),
        clock=FakeClock(),
    )
    overview = queries.get_overview()
    assert (overview.total, overview.completed, overview.usage.cost_usd) == (0, 0, 0.0)
    assert overview.recent_events == ()
