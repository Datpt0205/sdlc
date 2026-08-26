"""SQLAlchemy ORM models — chỉ sống trong persistence adapter."""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    repository_path: Mapped[str] = mapped_column(Text)
    base_branch: Mapped[str] = mapped_column(String(200))
    worktree_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    branch_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    spec_original_path: Mapped[str] = mapped_column(Text)
    spec_artifact_path: Mapped[str] = mapped_column(Text)
    spec_sha256: Mapped[str] = mapped_column(String(64))
    figma_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    github_context_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    additional_context_json: Mapped[str] = mapped_column(Text, default="[]")
    capabilities_json: Mapped[str] = mapped_column(Text, default="{}")
    run_title: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_profile: Mapped[str] = mapped_column(String(100), default="default")
    phase: Mapped[str] = mapped_column(String(40), default="CREATED")
    status: Mapped[str] = mapped_column(String(40), default="PENDING")
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    blocked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    repair_loops_used: Mapped[int] = mapped_column(Integer, default=0)
    verification_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_granted: Mapped[bool] = mapped_column(Boolean, default=False)
    commit_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pushed: Mapped[bool] = mapped_column(Boolean, default=False)
    pull_request_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    subagents_used: Mapped[int] = mapped_column(Integer, default=0)
    model_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    options_json: Mapped[str] = mapped_column(Text, default="{}")
    budget_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    started_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    completed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class RunEventRow(Base):
    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "sequence", name="uq_run_sequence"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    timestamp: Mapped[str] = mapped_column(String(40))
    type: Mapped[str] = mapped_column(String(80), index=True)
    source: Mapped[str] = mapped_column(String(40))
    actor_type: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[str] = mapped_column(String(200))
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    span_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ApprovalRow(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    action_type: Mapped[str] = mapped_column(String(40))
    request_payload_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(20), default="PENDING")
    requested_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolved_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolution_feedback: Mapped[str | None] = mapped_column(Text, nullable=True)


class AcceptanceItemRow(Base):
    __tablename__ = "acceptance_items"
    __table_args__ = (UniqueConstraint("run_id", "acceptance_ref", name="uq_run_acceptance_ref"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    acceptance_ref: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    implementation_status: Mapped[str] = mapped_column(String(20), default="pending")
    test_status: Mapped[str] = mapped_column(String(20), default="pending")
    review_status: Mapped[str] = mapped_column(String(20), default="pending")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")


class ArtifactRow(Base):
    """Index artifact của run — content sống ở filesystem, đây chỉ là metadata."""

    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("run_id", "relative_path", name="uq_run_artifact_path"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    kind: Mapped[str] = mapped_column(String(60))
    path: Mapped[str] = mapped_column(Text)
    relative_path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40), default="")


class CodingSessionRow(Base):
    """Một phiên coding executor của run (turns/tokens/cost)."""

    __tablename__ = "coding_sessions"
    __table_args__ = (UniqueConstraint("run_id", "session_index", name="uq_run_session_index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(36), index=True)
    session_index: Mapped[int] = mapped_column(Integer)
    provider: Mapped[str] = mapped_column(String(60))
    is_repair: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[str] = mapped_column(String(40), default="")
    completed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    success: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    turns: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
