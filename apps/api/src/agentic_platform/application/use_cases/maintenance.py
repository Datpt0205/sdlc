"""Retention cleanup — archive rồi purge run đã terminal (PLAN.md §40 Phase 6).

Nguyên tắc: `run_events` là append-only, nên use case này KHÔNG xoá lẻ event của
một run. Nó chỉ làm việc trên run đã terminal, ghi toàn bộ event ra file archive
JSONL trước, rồi purge trọn run đó (run + events + approvals + acceptance +
artifacts). Lịch sử không bị viết lại — nó được chuyển chỗ, còn nguyên vẹn.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import timedelta

from agentic_platform.application.errors import InvalidInputError
from agentic_platform.application.ports import (
    ClockPort,
    EventRepository,
    MaintenanceRepository,
    WorkspacePort,
)


@dataclass(frozen=True)
class RetentionReport:
    cutoff: str
    runs_purged: int
    events_archived: int
    archive_paths: tuple[str, ...]


class RetentionCleanupUseCase:
    def __init__(
        self,
        maintenance: MaintenanceRepository,
        events: EventRepository,
        workspace: WorkspacePort,
        clock: ClockPort,
        default_retention_days: int = 0,
    ) -> None:
        self._maintenance = maintenance
        self._events = events
        self._workspace = workspace
        self._clock = clock
        self._default_days = default_retention_days

    def execute(self, retention_days: int | None = None) -> RetentionReport:
        days = self._default_days if retention_days is None else retention_days
        if days <= 0:
            raise InvalidInputError(
                "retention_days phải > 0 (0 = tắt retention, không purge gì cả)"
            )
        cutoff = (self._clock.now() - timedelta(days=days)).isoformat()
        run_ids = self._maintenance.list_terminal_runs_before(cutoff)

        archived_paths: list[str] = []
        events_archived = 0
        purged = 0
        for run_id in run_ids:
            events = self._events.list_events(run_id)
            lines = [
                json.dumps(
                    {
                        "event_id": e.event_id,
                        "run_id": e.run_id,
                        "sequence": e.sequence,
                        "timestamp": e.timestamp,
                        "type": e.type,
                        "source": e.source,
                        "actor_type": e.actor_type,
                        "actor_id": e.actor_id,
                        "payload": e.payload,
                    },
                    ensure_ascii=False,
                )
                for e in events
            ]
            path = self._workspace.write_archive(f"{run_id}.jsonl", "\n".join(lines))
            archived_paths.append(path)
            events_archived += len(events)
            self._maintenance.purge_run(run_id)
            purged += 1

        return RetentionReport(
            cutoff=cutoff,
            runs_purged=purged,
            events_archived=events_archived,
            archive_paths=tuple(archived_paths),
        )
