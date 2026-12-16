"""Add Geniffy persistent engineering memory tables.

Revision ID: 0014_geniffy_memory
Revises: 0013_message_attachments
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_geniffy_memory"
down_revision: str | Sequence[str] | None = "0013_message_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names())

    if "memory_configurations" not in existing:
        op.create_table(
            "memory_configurations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("scope", sa.String(24), nullable=False),
            sa.Column("owner_id", sa.String(36), nullable=False),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True),
            sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("space_id", sa.String(128), nullable=False),
            sa.Column("auto_retrieve", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("auto_save", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("approval_policy", sa.String(40), nullable=False, server_default="auto_verified_only"),
            sa.Column("retention_days", sa.Integer(), nullable=True),
            sa.Column("config_json", sa.JSON(), nullable=False),
            sa.Column("last_retrieval_at", sa.DateTime(), nullable=True),
            sa.Column("last_synced_at", sa.DateTime(), nullable=True),
            sa.Column("deletion_pending", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("deletion_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("scope", "owner_id", name="uq_memory_config_scope_owner"),
        )
        op.create_index("ix_memory_configurations_scope", "memory_configurations", ["scope"])
        op.create_index("ix_memory_configurations_owner_id", "memory_configurations", ["owner_id"])
        op.create_index("ix_memory_configurations_workspace_id", "memory_configurations", ["workspace_id"])
        op.create_index("ix_memory_configurations_repo_id", "memory_configurations", ["repo_id"])
        op.create_index("ix_memory_configurations_space_id", "memory_configurations", ["space_id"])

    if "memory_sync_events" not in existing:
        op.create_table(
            "memory_sync_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("scope", sa.String(24), nullable=False),
            sa.Column("owner_id", sa.String(36), nullable=False),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column(
                "workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="SET NULL"), nullable=True
            ),
            sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True),
            sa.Column("space_id", sa.String(128), nullable=False),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("source_ref", sa.String(128), nullable=False),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("sanitized_text", sa.Text(), nullable=False),
            sa.Column("labels_json", sa.JSON(), nullable=False),
            sa.Column("idempotency_key", sa.String(64), nullable=False, unique=True),
            sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("next_retry_at", sa.DateTime(), nullable=False),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("external_source_id", sa.String(128), nullable=True),
            sa.Column("correlation_id", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_attempted_at", sa.DateTime(), nullable=True),
            sa.Column("synced_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_memory_sync_events_scope", "memory_sync_events", ["scope"])
        op.create_index("ix_memory_sync_events_owner_id", "memory_sync_events", ["owner_id"])
        op.create_index("ix_memory_sync_events_user_id", "memory_sync_events", ["user_id"])
        op.create_index("ix_memory_sync_events_workspace_id", "memory_sync_events", ["workspace_id"])
        op.create_index("ix_memory_sync_events_repo_id", "memory_sync_events", ["repo_id"])
        op.create_index("ix_memory_sync_events_space_id", "memory_sync_events", ["space_id"])
        op.create_index("ix_memory_sync_events_event_type", "memory_sync_events", ["event_type"])
        op.create_index("ix_memory_sync_events_source_ref", "memory_sync_events", ["source_ref"])
        op.create_index("ix_memory_sync_events_idempotency_key", "memory_sync_events", ["idempotency_key"])
        op.create_index("ix_memory_sync_events_status", "memory_sync_events", ["status"])
        op.create_index("ix_memory_sync_events_next_retry_at", "memory_sync_events", ["next_retry_at"])
        op.create_index("ix_memory_sync_events_correlation_id", "memory_sync_events", ["correlation_id"])
        op.create_index("ix_memory_sync_events_created_at", "memory_sync_events", ["created_at"])
        op.create_index("ix_memory_sync_status_next_retry", "memory_sync_events", ["status", "next_retry_at"])

    if "memory_operation_audits" not in existing:
        op.create_table(
            "memory_operation_audits",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("workspace_id", sa.String(36), nullable=True),
            sa.Column("repo_id", sa.String(36), nullable=True),
            sa.Column("scope", sa.String(24), nullable=False),
            sa.Column("owner_id", sa.String(36), nullable=False),
            sa.Column("operation", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("detail", sa.Text(), nullable=True),
            sa.Column("correlation_id", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_memory_operation_audits_user_id", "memory_operation_audits", ["user_id"])
        op.create_index("ix_memory_operation_audits_workspace_id", "memory_operation_audits", ["workspace_id"])
        op.create_index("ix_memory_operation_audits_repo_id", "memory_operation_audits", ["repo_id"])
        op.create_index("ix_memory_operation_audits_scope", "memory_operation_audits", ["scope"])
        op.create_index("ix_memory_operation_audits_owner_id", "memory_operation_audits", ["owner_id"])
        op.create_index("ix_memory_operation_audits_operation", "memory_operation_audits", ["operation"])
        op.create_index("ix_memory_operation_audits_status", "memory_operation_audits", ["status"])
        op.create_index("ix_memory_operation_audits_correlation_id", "memory_operation_audits", ["correlation_id"])
        op.create_index("ix_memory_operation_audits_created_at", "memory_operation_audits", ["created_at"])


def downgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    existing = set(inspector.get_table_names())
    if "memory_operation_audits" in existing:
        op.drop_table("memory_operation_audits")
    if "memory_sync_events" in existing:
        op.drop_table("memory_sync_events")
    if "memory_configurations" in existing:
        op.drop_table("memory_configurations")
