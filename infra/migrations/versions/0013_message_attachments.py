"""Add image attachments for chat messages.

Revision ID: 0013_message_attachments
Revises: 0012_ide_terminal_and_provider_metadata
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_message_attachments"
down_revision: str | Sequence[str] | None = "0012_ide_terminal_and_provider_metadata"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The development server creates missing tables on startup, so this may already exist.
    if "message_attachments" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "message_attachments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.String(36), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_message_attachments_session_id", "message_attachments", ["session_id"])
    op.create_index("ix_message_attachments_message_id", "message_attachments", ["message_id"])


def downgrade() -> None:
    if "message_attachments" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("message_attachments")
