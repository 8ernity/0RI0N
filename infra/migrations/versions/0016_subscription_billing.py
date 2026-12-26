"""Add workspace subscription, billing catalog, quotas, credits, invoices, and payment events.

Revision ID: 0016_subscription_billing
Revises: 0015_session_handoff_and_finding_triage
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_subscription_billing"
down_revision: str | Sequence[str] | None = "0015_session_handoff_and_finding_triage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_table(name: str) -> bool:
    return sa.inspect(op.get_bind()).has_table(name)


def upgrade() -> None:
    if not _has_table("billing_catalogs"):
        op.create_table(
            "billing_catalogs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
            sa.Column("config_json", sa.JSON(), nullable=False),
            sa.Column("updated_by", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )

    if not _has_table("billing_subscriptions"):
        op.create_table(
            "billing_subscriptions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "workspace_id",
                sa.String(36),
                sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "user_id",
                sa.String(36),
                sa.ForeignKey("users.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("status", sa.String(32), nullable=False, server_default="free"),
            sa.Column("plan_name", sa.String(120), nullable=False, server_default="Free"),
            sa.Column("billing_cycle", sa.String(16), nullable=False, server_default="monthly"),
            sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
            sa.Column("plan_config_json", sa.JSON(), nullable=False),
            sa.Column("recurring_price_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("annual_discount_percent", sa.Float(), nullable=False, server_default="0"),
            sa.Column("included_repository_slots", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("monitoring_frequency", sa.String(40), nullable=False, server_default="daily"),
            sa.Column("included_memory_agents", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("included_workflows", sa.Integer(), nullable=False, server_default="100"),
            sa.Column("included_team_seats", sa.Integer(), nullable=False, server_default="1"),
            sa.Column(
                "execution_infrastructure", sa.String(40), nullable=False, server_default="local"
            ),
            sa.Column("credits_balance", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("overage_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("monthly_spend_cap_cents", sa.Integer(), nullable=False, server_default="5000"),
            sa.Column("overage_price_cents", sa.Integer(), nullable=False, server_default="250"),
            sa.Column("payment_status", sa.String(32), nullable=False, server_default="not_required"),
            sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("current_period_start", sa.DateTime(), nullable=False),
            sa.Column("current_period_end", sa.DateTime(), nullable=False),
            sa.Column("cancelled_at", sa.DateTime(), nullable=True),
            sa.Column("stripe_customer_id", sa.String(128), nullable=True),
            sa.Column("stripe_subscription_id", sa.String(128), nullable=True),
            sa.Column("catalog_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("workspace_id", name="uq_billing_subscription_workspace"),
        )
        op.create_index("ix_billing_subscriptions_workspace_id", "billing_subscriptions", ["workspace_id"])
        op.create_index("ix_billing_subscriptions_user_id", "billing_subscriptions", ["user_id"])
        op.create_index("ix_billing_subscriptions_status", "billing_subscriptions", ["status"])
        op.create_index(
            "ix_billing_subscriptions_stripe_customer_id",
            "billing_subscriptions",
            ["stripe_customer_id"],
        )
        op.create_index(
            "ix_billing_subscriptions_stripe_subscription_id",
            "billing_subscriptions",
            ["stripe_subscription_id"],
        )

    if not _has_table("billing_usage_periods"):
        op.create_table(
            "billing_usage_periods",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "subscription_id",
                sa.String(36),
                sa.ForeignKey("billing_subscriptions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("period_start", sa.DateTime(), nullable=False),
            sa.Column("period_end", sa.DateTime(), nullable=False),
            sa.Column("included_limit", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("included_used", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("credits_used", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("overage_used", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("overage_spend_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "subscription_id", "period_start", name="uq_billing_usage_period"
            ),
        )
        op.create_index(
            "ix_billing_usage_periods_subscription_id", "billing_usage_periods", ["subscription_id"]
        )
        op.create_index(
            "ix_billing_usage_periods_workspace_id", "billing_usage_periods", ["workspace_id"]
        )
        op.create_index(
            "ix_billing_usage_periods_period_start", "billing_usage_periods", ["period_start"]
        )

    if not _has_table("billing_usage_reservations"):
        op.create_table(
            "billing_usage_reservations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "subscription_id",
                sa.String(36),
                sa.ForeignKey("billing_subscriptions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "usage_period_id",
                sa.String(36),
                sa.ForeignKey("billing_usage_periods.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("reference_type", sa.String(64), nullable=False, server_default="workflow"),
            sa.Column("reference_id", sa.String(128), nullable=True),
            sa.Column("idempotency_key", sa.String(160), nullable=True),
            sa.Column("units", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("included_units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("credit_units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("overage_units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("overage_amount_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(24), nullable=False, server_default="reserved"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("finalized_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("idempotency_key", name="uq_billing_reservation_idempotency"),
        )
        op.create_index(
            "ix_billing_usage_reservations_subscription_id",
            "billing_usage_reservations",
            ["subscription_id"],
        )
        op.create_index(
            "ix_billing_usage_reservations_usage_period_id",
            "billing_usage_reservations",
            ["usage_period_id"],
        )
        op.create_index(
            "ix_billing_usage_reservations_workspace_id",
            "billing_usage_reservations",
            ["workspace_id"],
        )
        op.create_index(
            "ix_billing_usage_reservations_reference_id",
            "billing_usage_reservations",
            ["reference_id"],
        )
        op.create_index(
            "ix_billing_usage_reservations_status",
            "billing_usage_reservations",
            ["status"],
        )

    if not _has_table("billing_usage_events"):
        op.create_table(
            "billing_usage_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column(
                "subscription_id",
                sa.String(36),
                sa.ForeignKey("billing_subscriptions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("units", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reference_type", sa.String(64), nullable=True),
            sa.Column("reference_id", sa.String(128), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_billing_usage_events_workspace_id", "billing_usage_events", ["workspace_id"])
        op.create_index("ix_billing_usage_events_user_id", "billing_usage_events", ["user_id"])
        op.create_index(
            "ix_billing_usage_events_subscription_id", "billing_usage_events", ["subscription_id"]
        )
        op.create_index("ix_billing_usage_events_event_type", "billing_usage_events", ["event_type"])
        op.create_index("ix_billing_usage_events_created_at", "billing_usage_events", ["created_at"])

    if not _has_table("billing_payments"):
        op.create_table(
            "billing_payments",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column(
                "subscription_id",
                sa.String(36),
                sa.ForeignKey("billing_subscriptions.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("provider", sa.String(24), nullable=False, server_default="stripe"),
            sa.Column("provider_ref", sa.String(255), nullable=True),
            sa.Column("idempotency_key", sa.String(160), nullable=True),
            sa.Column("kind", sa.String(32), nullable=False, server_default="subscription"),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
            sa.Column("description", sa.String(255), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("failure_reason", sa.Text(), nullable=True),
            sa.Column("paid_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("idempotency_key", name="uq_billing_payment_idempotency"),
        )
        op.create_index("ix_billing_payments_workspace_id", "billing_payments", ["workspace_id"])
        op.create_index("ix_billing_payments_subscription_id", "billing_payments", ["subscription_id"])
        op.create_index("ix_billing_payments_user_id", "billing_payments", ["user_id"])
        op.create_index("ix_billing_payments_provider_ref", "billing_payments", ["provider_ref"])
        op.create_index("ix_billing_payments_status", "billing_payments", ["status"])
        op.create_index("ix_billing_payments_created_at", "billing_payments", ["created_at"])

    if not _has_table("billing_invoices"):
        op.create_table(
            "billing_invoices",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column(
                "subscription_id",
                sa.String(36),
                sa.ForeignKey("billing_subscriptions.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("number", sa.String(64), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="paid"),
            sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("currency", sa.String(8), nullable=False, server_default="USD"),
            sa.Column("description", sa.String(255), nullable=False),
            sa.Column("line_items_json", sa.JSON(), nullable=False),
            sa.Column("provider_invoice_id", sa.String(255), nullable=True),
            sa.Column("period_start", sa.DateTime(), nullable=True),
            sa.Column("period_end", sa.DateTime(), nullable=True),
            sa.Column("due_at", sa.DateTime(), nullable=True),
            sa.Column("paid_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("number", name="uq_billing_invoice_number"),
        )
        op.create_index("ix_billing_invoices_workspace_id", "billing_invoices", ["workspace_id"])
        op.create_index("ix_billing_invoices_subscription_id", "billing_invoices", ["subscription_id"])
        op.create_index("ix_billing_invoices_status", "billing_invoices", ["status"])
        op.create_index("ix_billing_invoices_number", "billing_invoices", ["number"])
        op.create_index(
            "ix_billing_invoices_provider_invoice_id", "billing_invoices", ["provider_invoice_id"]
        )
        op.create_index("ix_billing_invoices_created_at", "billing_invoices", ["created_at"])

    if not _has_table("billing_webhook_events"):
        op.create_table(
            "billing_webhook_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("provider", sa.String(24), nullable=False, server_default="stripe"),
            sa.Column("event_id", sa.String(128), nullable=False),
            sa.Column("event_type", sa.String(128), nullable=False),
            sa.Column("payload_digest", sa.String(64), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="processed"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("received_at", sa.DateTime(), nullable=False),
            sa.Column("processed_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint(
                "provider", "event_id", name="uq_billing_webhook_event"
            ),
        )
        op.create_index("ix_billing_webhook_events_event_id", "billing_webhook_events", ["event_id"])

    if not _has_table("billing_entitlement_syncs"):
        op.create_table(
            "billing_entitlement_syncs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("platform", sa.String(24), nullable=False),
            sa.Column("device_id", sa.String(128), nullable=True),
            sa.Column("entitlement_version", sa.String(64), nullable=False),
            sa.Column("last_synced_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint(
                "workspace_id",
                "platform",
                "device_id",
                name="uq_billing_entitlement_sync",
            ),
        )
        op.create_index(
            "ix_billing_entitlement_syncs_workspace_id", "billing_entitlement_syncs", ["workspace_id"]
        )
        op.create_index(
            "ix_billing_entitlement_syncs_user_id", "billing_entitlement_syncs", ["user_id"]
        )
        op.create_index(
            "ix_billing_entitlement_syncs_platform", "billing_entitlement_syncs", ["platform"]
        )


def downgrade() -> None:
    for table in (
        "billing_entitlement_syncs",
        "billing_webhook_events",
        "billing_invoices",
        "billing_payments",
        "billing_usage_events",
        "billing_usage_reservations",
        "billing_usage_periods",
        "billing_subscriptions",
        "billing_catalogs",
    ):
        if _has_table(table):
            op.drop_table(table)
