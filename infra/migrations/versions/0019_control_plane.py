"""Add Multi-Agent Engineering Control Plane tables.

Revision ID: 0019_control_plane
Revises: 0018_chat_schedule_focus
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_control_plane"
down_revision: str | Sequence[str] | None = "0018_chat_schedule_focus"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("agent_registry"):
        op.create_table(
            "agent_registry",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "workspace_id",
                sa.String(36),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("agent_type", sa.String(40), nullable=False, index=True),
            sa.Column("adapter_kind", sa.String(40), nullable=False, server_default="cli_exec"),
            sa.Column("command_path", sa.String(512), nullable=True),
            sa.Column("capabilities_json", sa.JSON(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column(
                "connection_status",
                sa.String(40),
                nullable=False,
                server_default="available_unverified",
                index=True,
            ),
            sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("availability", sa.String(40), nullable=False, server_default="unknown"),
            sa.Column("last_verified_at", sa.DateTime(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "workspace_id", "agent_type", "name", name="uq_agent_registry_ws_type_name"
            ),
        )

    if not _has_table("engineering_tasks"):
        op.create_table(
            "engineering_tasks",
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
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending", index=True),
            sa.Column(
                "assigned_agent_id",
                sa.String(36),
                sa.ForeignKey("agent_registry.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column(
                "reviewer_agent_id",
                sa.String(36),
                sa.ForeignKey("agent_registry.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("memory_context_json", sa.JSON(), nullable=False),
            sa.Column("proposed_changes_summary", sa.Text(), nullable=True),
            sa.Column("consolidated_report", sa.Text(), nullable=True),
            sa.Column(
                "disagreement_detected", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
            sa.Column("disagreement_summary", sa.Text(), nullable=True),
            sa.Column("geniffy_synced_at", sa.DateTime(), nullable=True),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_by", sa.String(255), nullable=False, server_default="developer"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )

    if not _has_table("agent_executions"):
        op.create_table(
            "agent_executions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "task_id",
                sa.String(36),
                sa.ForeignKey("engineering_tasks.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column(
                "agent_id",
                sa.String(36),
                sa.ForeignKey("agent_registry.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("agent_name", sa.String(120), nullable=False),
            sa.Column("agent_type", sa.String(40), nullable=False),
            sa.Column("role", sa.String(32), nullable=False, server_default="investigator"),
            sa.Column("status", sa.String(32), nullable=False, server_default="pending", index=True),
            sa.Column("prompt_sent", sa.Text(), nullable=False, server_default=""),
            sa.Column("raw_output", sa.Text(), nullable=False, server_default=""),
            sa.Column("findings_json", sa.JSON(), nullable=False),
            sa.Column("verdict", sa.String(32), nullable=True),
            sa.Column("exit_code", sa.Integer(), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )

    if not _has_table("verification_runs"):
        op.create_table(
            "verification_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "task_id",
                sa.String(36),
                sa.ForeignKey("engineering_tasks.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("command", sa.Text(), nullable=False),
            sa.Column("working_dir", sa.String(512), nullable=False, server_default="."),
            sa.Column("status", sa.String(16), nullable=False, server_default="NOT_RUN", index=True),
            sa.Column("exit_code", sa.Integer(), nullable=True),
            sa.Column("stdout", sa.Text(), nullable=False, server_default=""),
            sa.Column("stderr", sa.Text(), nullable=False, server_default=""),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("executed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )

    if not _has_table("control_plane_approvals"):
        op.create_table(
            "control_plane_approvals",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "task_id",
                sa.String(36),
                sa.ForeignKey("engineering_tasks.id", ondelete="CASCADE"),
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
            sa.Column("action_type", sa.String(32), nullable=False, server_default="draft_pr"),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending", index=True),
            sa.Column("proposed_changes", sa.Text(), nullable=False, server_default=""),
            sa.Column(
                "verification_status", sa.String(16), nullable=False, server_default="NOT_RUN"
            ),
            sa.Column("requested_by", sa.String(255), nullable=False, server_default="orion"),
            sa.Column("decided_by", sa.String(255), nullable=True),
            sa.Column("decision_note", sa.Text(), nullable=True),
            sa.Column("decided_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    for table in (
        "control_plane_approvals",
        "verification_runs",
        "agent_executions",
        "engineering_tasks",
        "agent_registry",
    ):
        if _has_table(table):
            op.drop_table(table)
