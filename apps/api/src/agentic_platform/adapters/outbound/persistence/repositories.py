"""SQLite repositories — implement các persistence ports.

`run_events` append-only: chỉ INSERT, không UPDATE/DELETE.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from agentic_platform.application.dto import (
    CodingSessionRecord,
    RunArtifact,
    UsageTotals,
)
from agentic_platform.application.errors import NotFoundError
from agentic_platform.application.events import RunEvent
from agentic_platform.domain.approval.approval import (
    ApprovalAction,
    ApprovalRequest,
    ApprovalStatus,
)
from agentic_platform.domain.execution.run import ExecutionRun
from agentic_platform.domain.execution.values import (
    ExecutionBudget,
    RepositoryLocation,
    RunCapabilities,
    RunContext,
    RunOptions,
    RunPhase,
    SpecReference,
)
from agentic_platform.domain.workspace.workspace import AcceptanceItem

from .models import (
    AcceptanceItemRow,
    ApprovalRow,
    ArtifactRow,
    CodingSessionRow,
    RunEventRow,
    RunRow,
)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _parse_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _capabilities_of(raw: str | None) -> RunCapabilities:
    data = json.loads(raw or "{}")
    return RunCapabilities(
        skills=tuple(data.get("skills", [])),
        agents=tuple(data.get("agents", [])),
        mcp_servers=tuple(data.get("mcp_servers", [])),
    )


class SqliteRunRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, run: ExecutionRun) -> None:
        with self._sf() as session:
            session.add(self._to_row(run))
            session.commit()

    def get(self, run_id: str) -> ExecutionRun:
        with self._sf() as session:
            row = session.get(RunRow, run_id)
            if row is None:
                raise NotFoundError(f"Run không tồn tại: {run_id}")
            return self._to_domain(row)

    def save(self, run: ExecutionRun) -> None:
        with self._sf() as session:
            row = session.get(RunRow, run.id)
            if row is None:
                raise NotFoundError(f"Run không tồn tại: {run.id}")
            self._apply(row, run)
            session.commit()

    def list_all(self) -> list[ExecutionRun]:
        with self._sf() as session:
            rows = session.scalars(select(RunRow).order_by(RunRow.created_at.desc())).all()
            return [self._to_domain(r) for r in rows]

    def _to_row(self, run: ExecutionRun) -> RunRow:
        row = RunRow(id=run.id)
        self._apply(row, run)
        return row

    @staticmethod
    def _apply(row: RunRow, run: ExecutionRun) -> None:
        row.repository_path = run.repository.path
        row.base_branch = run.repository.base_branch
        row.worktree_path = run.worktree_path
        row.branch_name = run.branch_name
        row.spec_original_path = run.spec.original_path
        row.spec_artifact_path = run.spec.artifact_path
        row.spec_sha256 = run.spec.sha256
        row.figma_url = run.context.figma_url
        row.github_context_url = run.context.github_context_url
        row.additional_context_json = json.dumps(list(run.context.additional_context_paths))
        row.capabilities_json = json.dumps(
            {
                "skills": list(run.context.capabilities.skills),
                "agents": list(run.context.capabilities.agents),
                "mcp_servers": list(run.context.capabilities.mcp_servers),
            }
        )
        row.run_title = run.run_title
        row.model_profile = run.model_profile
        row.phase = run.phase.value
        row.status = run.status.value
        row.error_code = run.error_code
        row.blocked_reason = run.blocked_reason
        row.repair_loops_used = run.repair_loops_used
        row.verification_passed = run.verification_passed
        row.approval_granted = run.approval_granted
        row.commit_sha = run.commit_sha
        row.pushed = run.pushed
        row.pull_request_url = run.pull_request_url
        row.subagents_used = run.subagents_used
        row.model_cost_usd = run.model_cost_usd
        row.options_json = json.dumps(
            {
                "create_isolated_worktree": run.options.create_isolated_worktree,
                "require_commit_approval": run.options.require_commit_approval,
                "run_tests": run.options.run_tests,
                "allow_github_write": run.options.allow_github_write,
                "test_command": run.options.test_command,
            }
        )
        row.budget_json = json.dumps(
            {
                "max_coding_turns": run.budget.max_coding_turns,
                "max_repair_loops": run.budget.max_repair_loops,
                "max_runtime_minutes": run.budget.max_runtime_minutes,
                "max_subagents": run.budget.max_subagents,
                "max_model_budget_usd": run.budget.max_model_budget_usd,
            }
        )
        row.created_at = _iso(run.created_at)
        row.started_at = _iso(run.started_at)
        row.completed_at = _iso(run.completed_at)

    @staticmethod
    def _to_domain(row: RunRow) -> ExecutionRun:
        options = json.loads(row.options_json or "{}")
        budget = json.loads(row.budget_json or "{}")
        return ExecutionRun(
            id=row.id,
            repository=RepositoryLocation(path=row.repository_path, base_branch=row.base_branch),
            spec=SpecReference(
                original_path=row.spec_original_path,
                artifact_path=row.spec_artifact_path,
                sha256=row.spec_sha256,
            ),
            context=RunContext(
                figma_url=row.figma_url,
                github_context_url=row.github_context_url,
                additional_context_paths=tuple(json.loads(row.additional_context_json or "[]")),
                capabilities=_capabilities_of(row.capabilities_json),
            ),
            options=RunOptions(**options) if options else RunOptions(),
            budget=ExecutionBudget(**budget) if budget else ExecutionBudget(),
            run_title=row.run_title,
            model_profile=row.model_profile,
            phase=RunPhase(row.phase),
            worktree_path=row.worktree_path,
            branch_name=row.branch_name,
            error_code=row.error_code,
            blocked_reason=row.blocked_reason,
            repair_loops_used=row.repair_loops_used,
            verification_passed=row.verification_passed,
            approval_granted=row.approval_granted,
            commit_sha=row.commit_sha,
            pushed=row.pushed,
            pull_request_url=row.pull_request_url,
            subagents_used=row.subagents_used,
            model_cost_usd=row.model_cost_usd,
            created_at=_parse_dt(row.created_at),
            started_at=_parse_dt(row.started_at),
            completed_at=_parse_dt(row.completed_at),
        )


class SqliteEventRepository:
    """Append-only event store; sequence tăng dần per-run."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory
        self._lock = threading.Lock()

    def append(self, event: RunEvent) -> RunEvent:
        with self._lock, self._sf() as session:
            current = session.scalar(
                select(RunEventRow.sequence)
                .where(RunEventRow.run_id == event.run_id)
                .order_by(RunEventRow.sequence.desc())
                .limit(1)
            )
            sequence = (current or 0) + 1
            stamped = replace(
                event,
                sequence=sequence,
                timestamp=event.timestamp or datetime.now(UTC).isoformat(),
            )
            session.add(
                RunEventRow(
                    event_id=stamped.event_id,
                    run_id=stamped.run_id,
                    sequence=stamped.sequence,
                    timestamp=stamped.timestamp,
                    type=stamped.type,
                    source=stamped.source,
                    actor_type=stamped.actor_type,
                    actor_id=stamped.actor_id,
                    payload_json=json.dumps(stamped.payload, ensure_ascii=False),
                    trace_id=stamped.trace_id,
                    span_id=stamped.span_id,
                )
            )
            session.commit()
            return stamped

    def list_events(
        self, run_id: str, after_sequence: int = 0, limit: int | None = None
    ) -> list[RunEvent]:
        with self._sf() as session:
            stmt = (
                select(RunEventRow)
                .where(
                    RunEventRow.run_id == run_id,
                    RunEventRow.sequence > after_sequence,
                )
                .order_by(RunEventRow.sequence.asc())
            )
            if limit:
                stmt = stmt.limit(limit)
            return [self._to_domain(r) for r in session.scalars(stmt).all()]

    def latest_of_type(self, run_id: str, event_type: str) -> RunEvent | None:
        with self._sf() as session:
            row = session.scalar(
                select(RunEventRow)
                .where(RunEventRow.run_id == run_id, RunEventRow.type == event_type)
                .order_by(RunEventRow.sequence.desc())
                .limit(1)
            )
            return self._to_domain(row) if row else None

    def list_recent(self, limit: int = 20) -> list[RunEvent]:
        with self._sf() as session:
            rows = session.scalars(
                select(RunEventRow).order_by(RunEventRow.id.desc()).limit(limit)
            ).all()
            return [self._to_domain(r) for r in rows]

    def usage_totals(self) -> UsageTotals:
        with self._sf() as session:
            rows = session.scalars(
                select(RunEventRow.payload_json).where(RunEventRow.type == "coding.usage")
            ).all()
        input_tokens = output_tokens = 0
        cost = 0.0
        for raw in rows:
            payload = json.loads(raw or "{}")
            input_tokens += int(payload.get("input_tokens") or 0)
            output_tokens += int(payload.get("output_tokens") or 0)
            cost += float(payload.get("cost_usd") or 0.0)
        return UsageTotals(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=round(cost, 6),
            coding_sessions=len(rows),
        )

    @staticmethod
    def _to_domain(row: RunEventRow) -> RunEvent:
        return RunEvent(
            run_id=row.run_id,
            type=row.type,
            source=row.source,
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            payload=json.loads(row.payload_json or "{}"),
            event_id=row.event_id,
            sequence=row.sequence,
            timestamp=row.timestamp,
            trace_id=row.trace_id,
            span_id=row.span_id,
        )


class SqliteApprovalRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, approval: ApprovalRequest) -> None:
        with self._sf() as session:
            session.add(self._to_row(approval))
            session.commit()

    def get(self, approval_id: str) -> ApprovalRequest:
        with self._sf() as session:
            row = session.get(ApprovalRow, approval_id)
            if row is None:
                raise NotFoundError(f"Approval không tồn tại: {approval_id}")
            return self._to_domain(row)

    def save(self, approval: ApprovalRequest) -> None:
        with self._sf() as session:
            row = session.get(ApprovalRow, approval.id)
            if row is None:
                raise NotFoundError(f"Approval không tồn tại: {approval.id}")
            row.status = approval.status.value
            row.resolved_at = _iso(approval.resolved_at)
            row.resolution_feedback = approval.resolution_feedback
            session.commit()

    def list_for_run(self, run_id: str) -> list[ApprovalRequest]:
        with self._sf() as session:
            rows = session.scalars(
                select(ApprovalRow)
                .where(ApprovalRow.run_id == run_id)
                .order_by(ApprovalRow.requested_at.asc())
            ).all()
            return [self._to_domain(r) for r in rows]

    @staticmethod
    def _to_row(approval: ApprovalRequest) -> ApprovalRow:
        return ApprovalRow(
            id=approval.id,
            run_id=approval.run_id,
            action_type=approval.action.value,
            request_payload_json=json.dumps(approval.request_payload, ensure_ascii=False),
            status=approval.status.value,
            requested_at=_iso(approval.requested_at),
            resolved_at=_iso(approval.resolved_at),
            resolution_feedback=approval.resolution_feedback,
        )

    @staticmethod
    def _to_domain(row: ApprovalRow) -> ApprovalRequest:
        return ApprovalRequest(
            id=row.id,
            run_id=row.run_id,
            action=ApprovalAction(row.action_type),
            request_payload=json.loads(row.request_payload_json or "{}"),
            status=ApprovalStatus(row.status),
            requested_at=_parse_dt(row.requested_at),
            resolved_at=_parse_dt(row.resolved_at),
            resolution_feedback=row.resolution_feedback,
        )


class SqliteAcceptanceRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def replace_for_run(self, run_id: str, items: list[AcceptanceItem]) -> None:
        with self._sf() as session:
            for row in session.scalars(
                select(AcceptanceItemRow).where(AcceptanceItemRow.run_id == run_id)
            ).all():
                session.delete(row)
            for item in items:
                session.add(
                    AcceptanceItemRow(
                        run_id=item.run_id,
                        acceptance_ref=item.acceptance_ref,
                        text=item.text,
                        implementation_status=item.implementation_status,
                        test_status=item.test_status,
                        review_status=item.review_status,
                        evidence_json=json.dumps(list(item.evidence)),
                    )
                )
            session.commit()

    def list_for_run(self, run_id: str) -> list[AcceptanceItem]:
        with self._sf() as session:
            rows = session.scalars(
                select(AcceptanceItemRow)
                .where(AcceptanceItemRow.run_id == run_id)
                .order_by(AcceptanceItemRow.acceptance_ref.asc())
            ).all()
            return [
                AcceptanceItem(
                    run_id=r.run_id,
                    acceptance_ref=r.acceptance_ref,
                    text=r.text,
                    implementation_status=r.implementation_status,
                    test_status=r.test_status,
                    review_status=r.review_status,
                    evidence=tuple(json.loads(r.evidence_json or "[]")),
                )
                for r in rows
            ]

    def update_statuses(
        self,
        run_id: str,
        implementation_status: str | None = None,
        test_status: str | None = None,
        review_status: str | None = None,
    ) -> None:
        with self._sf() as session:
            rows = session.scalars(
                select(AcceptanceItemRow).where(AcceptanceItemRow.run_id == run_id)
            ).all()
            for row in rows:
                if implementation_status:
                    row.implementation_status = implementation_status
                if test_status:
                    row.test_status = test_status
                if review_status:
                    row.review_status = review_status
            session.commit()


class SqliteArtifactRepository:
    """Index artifact — cùng (run_id, relative_path) ghi lại thì cập nhật metadata."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, artifact: RunArtifact) -> RunArtifact:
        with self._sf() as session:
            row = session.scalar(
                select(ArtifactRow).where(
                    ArtifactRow.run_id == artifact.run_id,
                    ArtifactRow.relative_path == artifact.relative_path,
                )
            )
            if row is None:
                row = ArtifactRow(
                    run_id=artifact.run_id,
                    relative_path=artifact.relative_path,
                )
                session.add(row)
            row.kind = artifact.kind
            row.path = artifact.path
            row.size_bytes = artifact.size_bytes
            row.created_at = artifact.created_at
            session.commit()
            return replace(artifact, id=row.id)

    def list_for_run(self, run_id: str) -> list[RunArtifact]:
        with self._sf() as session:
            rows = session.scalars(
                select(ArtifactRow)
                .where(ArtifactRow.run_id == run_id)
                .order_by(ArtifactRow.id.asc())
            ).all()
            return [
                RunArtifact(
                    run_id=r.run_id,
                    kind=r.kind,
                    path=r.path,
                    relative_path=r.relative_path,
                    size_bytes=r.size_bytes,
                    created_at=r.created_at,
                    id=r.id,
                )
                for r in rows
            ]


class SqliteCodingSessionRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def start(self, session_record: CodingSessionRecord) -> CodingSessionRecord:
        with self._sf() as session:
            row = CodingSessionRow(
                run_id=session_record.run_id,
                session_index=session_record.session_index,
                provider=session_record.provider,
                is_repair=session_record.is_repair,
                started_at=session_record.started_at,
            )
            session.add(row)
            session.commit()
            return replace(session_record, id=row.id)

    def finish(self, session_record: CodingSessionRecord) -> None:
        if session_record.id is None:
            return
        with self._sf() as session:
            row = session.get(CodingSessionRow, session_record.id)
            if row is None:
                return
            row.completed_at = session_record.completed_at
            row.success = session_record.success
            row.turns = session_record.turns
            row.input_tokens = session_record.input_tokens
            row.output_tokens = session_record.output_tokens
            row.cost_usd = session_record.cost_usd
            row.error = session_record.error
            session.commit()

    def list_for_run(self, run_id: str) -> list[CodingSessionRecord]:
        with self._sf() as session:
            rows = session.scalars(
                select(CodingSessionRow)
                .where(CodingSessionRow.run_id == run_id)
                .order_by(CodingSessionRow.session_index.asc())
            ).all()
            return [
                CodingSessionRecord(
                    run_id=r.run_id,
                    session_index=r.session_index,
                    provider=r.provider,
                    is_repair=r.is_repair,
                    started_at=r.started_at,
                    completed_at=r.completed_at,
                    success=r.success,
                    turns=r.turns,
                    input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens,
                    cost_usd=r.cost_usd,
                    error=r.error,
                    id=r.id,
                )
                for r in rows
            ]


class SqliteMaintenanceRepository:
    """Retention purge — chỉ tác động lên run ĐÃ terminal, purge trọn gói.

    Không có đường nào ở đây sửa hoặc xoá lẻ event của một run đang sống:
    `run_events` với run còn sống vẫn append-only."""

    _TERMINAL = ("COMPLETED", "FAILED", "CANCELLED")

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def list_terminal_runs_before(self, cutoff_iso: str) -> list[str]:
        with self._sf() as session:
            rows = session.scalars(
                select(RunRow.id)
                .where(
                    RunRow.status.in_(self._TERMINAL),
                    RunRow.completed_at.is_not(None),
                    RunRow.completed_at < cutoff_iso,
                )
                .order_by(RunRow.completed_at.asc())
            ).all()
            return list(rows)

    def purge_run(self, run_id: str) -> int:
        with self._sf() as session:
            row = session.get(RunRow, run_id)
            if row is None:
                raise NotFoundError(f"Run không tồn tại: {run_id}")
            if row.status not in self._TERMINAL:
                raise NotFoundError(f"Run {run_id} chưa terminal — không purge")
            events = session.scalars(select(RunEventRow).where(RunEventRow.run_id == run_id)).all()
            for event_row in events:
                session.delete(event_row)
            for model in (ApprovalRow, AcceptanceItemRow, ArtifactRow, CodingSessionRow):
                for child in session.scalars(select(model).where(model.run_id == run_id)).all():
                    session.delete(child)
            session.delete(row)
            session.commit()
            return len(events)
