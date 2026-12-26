"""Add repeating chat task schedules.

Revision ID: 0017_chat_schedules
Revises: 0016_subscription_billing
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_chat_schedules"
down_revision: str | Sequence[str] | None = "0016_subscription_billing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if _has_table("chat_schedules"):
        return
    op.create_table(
        "chat_schedules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "session_id",
            sa.String(36),
            sa.ForeignKey("sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("repeat", sa.String(20), nullable=False, server_default="daily"),
        sa.Column("time_of_day", sa.String(5), nullable=False, server_default="09:00"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("ends_at", sa.DateTime(), nullable=True),
        sa.Column("max_runs", sa.Integer(), nullable=True),
        sa.Column("runs_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_chat_schedules_session_id", "chat_schedules", ["session_id"])
    op.create_index("ix_chat_schedules_workspace_id", "chat_schedules", ["workspace_id"])
    op.create_index("ix_chat_schedules_user_id", "chat_schedules", ["user_id"])
    op.create_index("ix_chat_schedules_status", "chat_schedules", ["status"])
    op.create_index("ix_chat_schedules_next_run_at", "chat_schedules", ["next_run_at"])


def downgrade() -> None:
    if _has_table("chat_schedules"):
        op.drop_table("chat_schedules")
