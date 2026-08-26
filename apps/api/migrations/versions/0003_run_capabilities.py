"""Capability selection (skill/subagent/MCP) của run.

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-20
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_COLUMN = sa.Column("capabilities_json", sa.Text(), nullable=False, server_default="{}")


def upgrade() -> None:
    bind = op.get_bind()
    existing = {c["name"] for c in sa.inspect(bind).get_columns("runs")}
    if _COLUMN.name not in existing:
        op.add_column("runs", _COLUMN)


def downgrade() -> None:
    op.drop_column("runs", _COLUMN.name)
