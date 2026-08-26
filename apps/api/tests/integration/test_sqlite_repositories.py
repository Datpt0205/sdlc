"""Integration — SQLite repositories với temp DB."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from agentic_platform.adapters.outbound.persistence.repositories import (
    SqliteAcceptanceRepository,
    SqliteApprovalRepository,
    SqliteArtifactRepository,
    SqliteCodingSessionRepository,
    SqliteEventRepository,
    SqliteMaintenanceRepository,
    SqliteRunRepository,
)
from agentic_platform.application.dto import CodingSessionRecord, RunArtifact
from agentic_platform.application.errors import NotFoundError
from agentic_platform.application.events import RunEvent
from agentic_platform.domain.approval.approval import ApprovalAction, ApprovalRequest
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    RepositoryLocation,
    RunPhase,
    SpecReference,
)
from agentic_platform.domain.workspace.workspace import AcceptanceItem
from agentic_platform.infrastructure.db import create_db


@pytest.fixture()
def session_factory(tmp_path):
    _, sf = create_db(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    return sf


def make_run(run_id: str = "r1") -> ExecutionRun:
    return ExecutionRun(
        id=run_id,
        repository=RepositoryLocation("C:/repo", "main"),
        spec=SpecReference("C:/s.md", "C:/data/s.md", "abc"),
        created_at=datetime(2026, 8, 19, tzinfo=UTC),
    )


def test_run_roundtrip(session_factory) -> None:
    repo = SqliteRunRepository(session_factory)
    run = make_run()
    repo.add(run)
    run.transition_to(RunPhase.PREFLIGHT, datetime(2026, 8, 19, tzinfo=UTC))
    repo.save(run)
    loaded = repo.get("r1")
    assert loaded.phase is RunPhase.PREFLIGHT
    assert loaded.repository.path == "C:/repo"
    assert loaded.spec.sha256 == "abc"
    assert loaded.budget.max_repair_loops == 2
    assert repo.list_all()[0].id == "r1"


def test_run_not_found(session_factory) -> None:
    repo = SqliteRunRepository(session_factory)
    with pytest.raises(NotFoundError):
        repo.get("nope")


def test_event_append_assigns_monotonic_sequence(session_factory) -> None:
    repo = SqliteEventRepository(session_factory)
    e1 = repo.append(RunEvent(run_id="r1", type="run.created"))
    e2 = repo.append(RunEvent(run_id="r1", type="run.started"))
    other = repo.append(RunEvent(run_id="r2", type="run.created"))
    assert (e1.sequence, e2.sequence) == (1, 2)
    assert other.sequence == 1, "sequence phải per-run"
    assert e1.timestamp  # timestamp được gán khi append

    events = repo.list_events("r1")
    assert [e.type for e in events] == ["run.created", "run.started"]
    assert repo.list_events("r1", after_sequence=1)[0].sequence == 2
    latest = repo.latest_of_type("r1", "run.created")
    assert latest is not None and latest.sequence == 1


def test_approval_roundtrip(session_factory) -> None:
    repo = SqliteApprovalRepository(session_factory)
    approval = ApprovalRequest(
        run_id="r1",
        action=ApprovalAction.COMMIT,
        request_payload={"files": 3},
        requested_at=datetime(2026, 8, 19, tzinfo=UTC),
    )
    repo.add(approval)
    approval.approve(datetime(2026, 8, 19, tzinfo=UTC), "ok")
    repo.save(approval)
    loaded = repo.get(approval.id)
    assert loaded.status.value == "APPROVED"
    assert loaded.request_payload == {"files": 3}
    assert repo.list_for_run("r1")[0].id == approval.id


def test_acceptance_replace_and_update(session_factory) -> None:
    repo = SqliteAcceptanceRepository(session_factory)
    repo.replace_for_run(
        "r1",
        [
            AcceptanceItem(run_id="r1", acceptance_ref="AC-01", text="a"),
            AcceptanceItem(run_id="r1", acceptance_ref="AC-02", text="b"),
        ],
    )
    repo.update_statuses("r1", implementation_status="implemented", test_status="tested")
    items = repo.list_for_run("r1")
    assert [i.acceptance_ref for i in items] == ["AC-01", "AC-02"]
    assert all(i.implementation_status == "implemented" for i in items)
    assert all(i.test_status == "tested" for i in items)


# ── Artifacts / coding sessions / retention purge ────────────────────


def test_artifact_index_roundtrip_and_dedup(session_factory) -> None:
    SqliteRunRepository(session_factory).add(make_run())
    repo = SqliteArtifactRepository(session_factory)
    repo.add(
        RunArtifact(
            run_id="r1",
            kind="review_findings",
            path="C:/data/r1/findings/review.json",
            relative_path="findings/review.json",
            size_bytes=10,
            created_at="2026-08-20T00:00:00+00:00",
        )
    )
    # ghi lại cùng path (repair loop) ⇒ cập nhật, không nhân bản
    repo.add(
        RunArtifact(
            run_id="r1",
            kind="review_findings",
            path="C:/data/r1/findings/review.json",
            relative_path="findings/review.json",
            size_bytes=99,
            created_at="2026-08-20T01:00:00+00:00",
        )
    )
    items = repo.list_for_run("r1")
    assert len(items) == 1
    assert items[0].size_bytes == 99


def test_coding_session_start_then_finish(session_factory) -> None:
    SqliteRunRepository(session_factory).add(make_run())
    repo = SqliteCodingSessionRepository(session_factory)
    started = repo.start(
        CodingSessionRecord(
            run_id="r1", session_index=0, provider="claude_cli", started_at="2026-08-20T00:00:00"
        )
    )
    assert started.id is not None
    repo.finish(
        CodingSessionRecord(
            run_id="r1",
            session_index=0,
            provider="claude_cli",
            started_at="2026-08-20T00:00:00",
            completed_at="2026-08-20T00:05:00",
            success=True,
            turns=5,
            input_tokens=100,
            output_tokens=30,
            cost_usd=0.12,
            id=started.id,
        )
    )
    records = repo.list_for_run("r1")
    assert len(records) == 1
    assert records[0].turns == 5
    assert records[0].cost_usd == 0.12


def test_retention_purges_only_terminal_runs(session_factory) -> None:
    runs = SqliteRunRepository(session_factory)
    events = SqliteEventRepository(session_factory)

    done = make_run("r-done")
    done.phase = RunPhase.COMPLETED
    done.completed_at = datetime(2026, 1, 1, tzinfo=UTC)
    runs.add(done)
    events.append(RunEvent(run_id="r-done", type="run.completed"))

    live = make_run("r-live")
    runs.add(live)
    events.append(RunEvent(run_id="r-live", type="run.started"))

    maintenance = SqliteMaintenanceRepository(session_factory)
    cutoff = datetime(2026, 6, 1, tzinfo=UTC).isoformat()
    assert maintenance.list_terminal_runs_before(cutoff) == ["r-done"]

    assert maintenance.purge_run("r-done") == 1
    with pytest.raises(NotFoundError):
        runs.get("r-done")
    assert events.list_events("r-done") == []

    # run đang sống không bị đụng tới — event log còn nguyên
    assert runs.get("r-live").id == "r-live"
    assert len(events.list_events("r-live")) == 1


def test_retention_refuses_to_purge_live_run(session_factory) -> None:
    runs = SqliteRunRepository(session_factory)
    runs.add(make_run("r-live"))
    maintenance = SqliteMaintenanceRepository(session_factory)
    with pytest.raises(NotFoundError):
        maintenance.purge_run("r-live")
    assert runs.get("r-live").id == "r-live"


def test_run_roundtrip_keeps_external_write_state(session_factory) -> None:
    repo = SqliteRunRepository(session_factory)
    run = make_run("r-pr")
    run.commit_sha = "abc"
    run.pushed = True
    run.pull_request_url = "https://github.com/o/r/pull/3"
    run.subagents_used = 4
    run.model_cost_usd = 1.25
    repo.add(run)
    loaded = repo.get("r-pr")
    assert loaded.pushed is True
    assert loaded.pull_request_url == "https://github.com/o/r/pull/3"
    assert loaded.subagents_used == 4
    assert loaded.model_cost_usd == 1.25
