"""Approval context — human gate cho external write (ADR-008)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class ApprovalAction(StrEnum):
    COMMIT = "COMMIT"
    PUSH = "PUSH"
    CREATE_PR = "CREATE_PR"
    DANGEROUS_COMMAND = "DANGEROUS_COMMAND"
    BREAKING_MIGRATION = "BREAKING_MIGRATION"


class ApprovalStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class ApprovalError(Exception):
    pass


class ApprovalAlreadyResolvedError(ApprovalError):
    def __init__(self, status: str) -> None:
        super().__init__(f"Approval already resolved: {status}")


@dataclass
class ApprovalRequest:
    run_id: str
    action: ApprovalAction
    request_payload: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    status: ApprovalStatus = ApprovalStatus.PENDING
    requested_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_feedback: str | None = None

    def approve(self, now: datetime, feedback: str | None = None) -> None:
        self._resolve(ApprovalStatus.APPROVED, now, feedback)

    def reject(self, now: datetime, feedback: str | None = None) -> None:
        self._resolve(ApprovalStatus.REJECTED, now, feedback)

    def _resolve(self, status: ApprovalStatus, now: datetime, feedback: str | None) -> None:
        if self.status is not ApprovalStatus.PENDING:
            raise ApprovalAlreadyResolvedError(self.status.value)
        self.status = status
        self.resolved_at = now
        self.resolution_feedback = feedback
