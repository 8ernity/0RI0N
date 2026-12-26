"""Add automation focus scope and minimum severity to chat schedules.

Revision ID: 0018_chat_schedule_focus
Revises: 0017_chat_schedules
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018_chat_schedule_focus"
down_revision: str | Sequence[str] | None = "0017_chat_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(table):
        return set()
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    columns = _columns("chat_schedules")
    if not columns:
        return
    with op.batch_alter_table("chat_schedules") as batch:
        if "automation_scope_json" not in columns:
            batch.add_column(
                sa.Column(
                    "automation_scope_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'[\"all\"]'"),
                )
            )
        if "min_severity" not in columns:
            batch.add_column(
                sa.Column(
                    "min_severity",
                    sa.String(16),
                    nullable=False,
                    server_default="low",
                )
            )


def downgrade() -> None:
    columns = _columns("chat_schedules")
    if not columns:
        return
    with op.batch_alter_table("chat_schedules") as batch:
        if "automation_scope_json" in columns:
            batch.drop_column("automation_scope_json")
        if "min_severity" in columns:
            batch.drop_column("min_severity")
