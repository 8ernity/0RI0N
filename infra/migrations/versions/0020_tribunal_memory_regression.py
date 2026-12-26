"""Add Longitudinal Regression Intelligence tables.

Revision ID: 0020_tribunal_memory_regression
Revises: 0019_control_plane
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_tribunal_memory_regression"
down_revision: str | Sequence[str] | None = "0019_control_plane"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("historical_findings"):
        op.create_table(
            "historical_findings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "workspace_id",
                sa.String(36),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "repo_id",
                sa.String(36),
                sa.ForeignKey("repositories.id", ondelete="SET NULL"),
                nullable=True,
                index=True,
            ),
            sa.Column(
                "source_task_id",
                sa.String(36),
                sa.ForeignKey("engineering_tasks.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "source_vulnerability_id",
                sa.String(36),
                sa.ForeignKey("vulnerability_findings.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("finding_type", sa.String(40), nullable=False, server_default="bug", index=True),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("branch", sa.String(120), nullable=False, server_default="main"),
            sa.Column("commit_sha", sa.String(40), nullable=True, index=True),
            sa.Column("fixed_commit_sha", sa.String(40), nullable=True),
            sa.Column("affected_files_json", sa.JSON(), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False, server_default="medium", index=True),
            sa.Column("classification", sa.String(24), nullable=False, server_default="NEW", index=True),
            sa.Column("resolution_summary", sa.Text(), nullable=True),
            sa.Column("reproduction_command", sa.Text(), nullable=True),
            sa.Column("evidence_ref", sa.String(255), nullable=True),
            sa.Column("geniffy_event_id", sa.String(36), nullable=True),
            sa.Column("last_checked_commit_sha", sa.String(40), nullable=True),
            sa.Column("last_checked_at", sa.DateTime(), nullable=True),
            sa.Column("recurrence_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_by", sa.String(255), nullable=False, server_default="orion"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )

    if not _has_table("regression_checks"):
        op.create_table(
            "regression_checks",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "finding_id",
                sa.String(36),
                sa.ForeignKey("historical_findings.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "workspace_id",
                sa.String(36),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("commit_sha", sa.String(40), nullable=True, index=True),
            sa.Column("branch", sa.String(120), nullable=True),
            sa.Column("trigger", sa.String(40), nullable=False, server_default="manual"),
            sa.Column("command", sa.Text(), nullable=False),
            sa.Column("tool_version", sa.String(120), nullable=True),
            sa.Column("check_status", sa.String(16), nullable=False, server_default="NOT_RUN"),
            sa.Column("classification", sa.String(24), nullable=False, server_default="NEEDS_REVIEW"),
            sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
            sa.Column("exit_code", sa.Integer(), nullable=True),
            sa.Column("stdout", sa.Text(), nullable=False, server_default=""),
            sa.Column("stderr", sa.Text(), nullable=False, server_default=""),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("artifact_ref", sa.String(255), nullable=True),
            sa.Column("executed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    if _has_table("regression_checks"):
        op.drop_table("regression_checks")
    if _has_table("historical_findings"):
        op.drop_table("historical_findings")
