"""Add session continuity handoff links and finding triage Geniffy provenance.

Revision ID: 0015_session_handoff_and_finding_triage
Revises: 0014_geniffy_memory
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_session_handoff_and_finding_triage"
down_revision: str | Sequence[str] | None = "0014_geniffy_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _existing_columns(table_name: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {col["name"] for col in inspector.get_columns(table_name)}


def upgrade() -> None:
    session_cols = _existing_columns("sessions")
    with op.batch_alter_table("sessions") as batch_op:
        if "parent_session_id" not in session_cols:
            batch_op.add_column(sa.Column("parent_session_id", sa.String(36), nullable=True))
            batch_op.create_foreign_key(
                "fk_sessions_parent_session_id",
                "sessions",
                ["parent_session_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch_op.create_index("ix_sessions_parent_session_id", ["parent_session_id"])
        if "parent_session_title" not in session_cols:
            batch_op.add_column(sa.Column("parent_session_title", sa.String(255), nullable=True))
        if "handoff_source_id" not in session_cols:
            batch_op.add_column(sa.Column("handoff_source_id", sa.String(128), nullable=True))

    finding_cols = _existing_columns("vulnerability_findings")
    with op.batch_alter_table("vulnerability_findings") as batch_op:
        if "triage_reason" not in finding_cols:
            batch_op.add_column(sa.Column("triage_reason", sa.Text(), nullable=True))
        if "triaged_by" not in finding_cols:
            batch_op.add_column(sa.Column("triaged_by", sa.String(36), nullable=True))
            batch_op.create_foreign_key(
                "fk_findings_triaged_by",
                "users",
                ["triaged_by"],
                ["id"],
            )
        if "triaged_at" not in finding_cols:
            batch_op.add_column(sa.Column("triaged_at", sa.DateTime(), nullable=True))
        if "triage_memory_source_id" not in finding_cols:
            batch_op.add_column(sa.Column("triage_memory_source_id", sa.String(128), nullable=True))


def downgrade() -> None:
    finding_cols = _existing_columns("vulnerability_findings")
    with op.batch_alter_table("vulnerability_findings") as batch_op:
        for col in ("triage_memory_source_id", "triaged_at", "triaged_by", "triage_reason"):
            if col in finding_cols:
                batch_op.drop_column(col)

    session_cols = _existing_columns("sessions")
    with op.batch_alter_table("sessions") as batch_op:
        if "handoff_source_id" in session_cols:
            batch_op.drop_column("handoff_source_id")
        if "parent_session_title" in session_cols:
            batch_op.drop_column("parent_session_title")
        if "parent_session_id" in session_cols:
            batch_op.drop_index("ix_sessions_parent_session_id")
            batch_op.drop_column("parent_session_id")
