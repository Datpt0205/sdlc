"""External write (push/PR), budget counters, artifacts + coding_sessions.

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from agentic_platform.adapters.outbound.persistence.models import (
    ArtifactRow,
    CodingSessionRow,
)

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_NEW_RUN_COLUMNS = (
    sa.Column("pushed", sa.Boolean(), nullable=False, server_default=sa.false()),
    sa.Column("pull_request_url", sa.Text(), nullable=True),
    sa.Column("subagents_used", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("model_cost_usd", sa.Float(), nullable=False, server_default="0"),
)


def upgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("runs")}
    for column in _NEW_RUN_COLUMNS:
        if column.name not in existing:
            op.add_column("runs", column)
    # Bảng mới định nghĩa một nơi duy nhất (models.py).
    ArtifactRow.__table__.create(bind, checkfirst=True)
    CodingSessionRow.__table__.create(bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    CodingSessionRow.__table__.drop(bind, checkfirst=True)
    ArtifactRow.__table__.drop(bind, checkfirst=True)
    for column in _NEW_RUN_COLUMNS:
        op.drop_column("runs", column.name)
