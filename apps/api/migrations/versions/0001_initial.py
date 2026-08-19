"""Initial schema — runs, run_events, approvals, acceptance_items.

Revision ID: 0001
Revises:
Create Date: 2026-08-19
"""

from __future__ import annotations

from alembic import op

from agentic_platform.adapters.outbound.persistence.models import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Schema định nghĩa một nơi duy nhất (models.py); migration đầu tạo từ metadata.
    Base.metadata.create_all(op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
