"""Workspace subscription lifecycle, entitlements, metering, credits, and payment events.

All quota checks and reservations happen server-side. Reservations use conditional
SQL updates plus row locks where supported so concurrent workflow creations cannot
overshoot included allowances, purchased credits, or the authorized monthly spend cap.
"""

from __future__ import annotations

import hashlib
import json
import logging
from calendar import monthrange
from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from orion_api.config import get_settings
from orion_api.db.models import (
    BillingEntitlementSync,
    BillingInvoice,
    BillingPayment,
    BillingSubscription,
    BillingUsageEvent,
    BillingUsagePeriod,
    BillingUsageReservation,
    BillingWebhookEvent,
    Repository,
    Workspace,
    WorkspaceMember,
)
from orion_api.services.billing_catalog import (
    CatalogValidationError,
    calculate_quote,
    get_catalog,
)
from orion_api.services.billing_gateway import (
    PaymentGatewayError,
    cancel_stripe_subscription,
    create_stripe_checkout_session,
    verify_stripe_signature,
)
from sqlalchemy import desc, func, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

ACTIVE_PAID_STATUSES = ("active", "trialing", "past_due")


def _error(
    status_code: int, code: str, message: str, **extra: Any
) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    detail.update(extra)
    return HTTPException(status_code=status_code, detail=detail)


def _validation_error(exc: Exception) -> HTTPException:
    return _error(
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "INVALID_PRICING_SELECTION",
        str(exc),
    )


def add_months(value: datetime, months: int) -> datetime:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def period_end_for(billing_cycle: str, start: datetime) -> datetime:
    if billing_cycle == "yearly":
        return add_months(start, 12)
    return add_months(start, 1)


def _dt_from_epoch(value: Any) -> datetime | None:
    try:
        return datetime.utcfromtimestamp(int(value))
    except (TypeError, ValueError):
        return None


def _workflow_option(catalog: dict[str, Any], workflow_tier: str) -> dict[str, Any]:
    for option in catalog["resources"]["workflow_tier"]["options"]:
        if option.get("id") == workflow_tier:
            return option
    raise KeyError(workflow_tier)


def _plan_name(catalog: dict[str, Any], workflow_tier: str, billing_cycle: str) -> str:
    try:
        label = str(_workflow_option(catalog, workflow_tier)["label"])
    except KeyError:
        label = workflow_tier
    cycle_label = "Yearly" if billing_cycle == "yearly" else "Monthly"
    return f"ORION {label} - {cycle_label}"


def _free_included(catalog: dict[str, Any]) -> dict[str, Any]:
    return dict(catalog["free_plan"]["included"])


def _subscription_selection(sub: BillingSubscription) -> dict[str, Any]:
    config = sub.plan_config_json if isinstance(sub.plan_config_json, dict) else {}
    selection = config.get("selection")
    return selection if isinstance(selection, dict) else {}


async def get_or_create_subscription(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None = None,
    *,
    allow_missing_workspace: bool = False,
) -> BillingSubscription:
    """Returns the workspace subscription, lazily seeding the catalog free plan."""
    sub = await db.scalar(
        select(BillingSubscription).where(BillingSubscription.workspace_id == workspace_id)
    )
    if sub is not None:
        return sub
    workspace_exists = await db.scalar(select(Workspace.id).where(Workspace.id == workspace_id))
    if not workspace_exists:
        if allow_missing_workspace:
            raise LookupError(workspace_id)
        raise _error(status.HTTP_404_NOT_FOUND, "WORKSPACE_NOT_FOUND", "Workspace not found")
    catalog = await get_catalog(db)
    free = catalog["free_plan"]
    included = _free_included(catalog)
    now = datetime.utcnow()
    sub = BillingSubscription(
        id=str(uuid4()),
        workspace_id=workspace_id,
        user_id=user_id,
        status="free",
        plan_name=str(free["name"]),
        billing_cycle="monthly",
        currency=catalog["currency"],
        plan_config_json={
            "tier": "free",
            "selection": {
                "repository_slots": int(included["repository_slots"]),
                "monitoring_frequency": included["monitoring_frequency"],
                "memory_agents": int(included["memory_agents"]),
                "workflow_tier": "free",
                "execution_infrastructure": included["execution_infrastructure"],
                "team_seats": int(included["team_seats"]),
            },
            "effective_monthly_cents": 0,
        },
        recurring_price_cents=0,
        annual_discount_percent=float(catalog["annual_discount_percent"]),
        included_repository_slots=int(included["repository_slots"]),
        monitoring_frequency=str(included["monitoring_frequency"]),
        included_memory_agents=int(included["memory_agents"]),
        included_workflows=int(included["workflow_limit"]),
        included_team_seats=int(included["team_seats"]),
        execution_infrastructure=str(included["execution_infrastructure"]),
        credits_balance=0,
        overage_enabled=bool(free.get("overage_enabled", False)),
        monthly_spend_cap_cents=int(free.get("monthly_spend_cap_cents", 0)),
        overage_price_cents=int(catalog["payg"]["workflow_credit_unit_price_cents"]),
        payment_status="not_required",
        cancel_at_period_end=False,
        current_period_start=now,
        current_period_end=period_end_for("monthly", now),
        catalog_version=int(catalog.get("version", 1)),
    )
    db.add(sub)
    await db.flush()
    await ensure_usage_period(db, sub, now=now)
    return sub


async def ensure_usage_period(
    db: AsyncSession,
    sub: BillingSubscription,
    *,
    now: datetime | None = None,
) -> BillingUsagePeriod:
    """Advances expired periods and returns the current metering row."""
    current = now or datetime.utcnow()
    while sub.current_period_end <= current:
        if sub.cancel_at_period_end and sub.status in ACTIVE_PAID_STATUSES:
            sub.status = "cancelled"
            sub.cancelled_at = current
            sub.cancel_at_period_end = False
        sub.current_period_start = sub.current_period_end
        sub.current_period_end = period_end_for(sub.billing_cycle, sub.current_period_start)
    period = await db.scalar(
        select(BillingUsagePeriod).where(
            BillingUsagePeriod.subscription_id == sub.id,
            BillingUsagePeriod.period_start == sub.current_period_start,
        )
    )
    if period is None:
        period = BillingUsagePeriod(
            id=str(uuid4()),
            subscription_id=sub.id,
            workspace_id=sub.workspace_id,
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
            included_limit=sub.included_workflows,
        )
        db.add(period)
        await db.flush()
    elif period.period_end != sub.current_period_end:
        period.period_end = sub.current_period_end
    return period


async def _reset_period(
    db: AsyncSession, sub: BillingSubscription, *, start: datetime | None = None
) -> BillingUsagePeriod:
    """Starts a fresh billing period with current allowance and zeroed period counters."""
    now = start or datetime.utcnow()
    sub.current_period_start = now
    sub.current_period_end = period_end_for(sub.billing_cycle, now)
    sub.plan_config_json = {
        **(sub.plan_config_json or {}),
    }
    period = await db.scalar(
        select(BillingUsagePeriod).where(
            BillingUsagePeriod.subscription_id == sub.id,
            BillingUsagePeriod.period_start == sub.current_period_start,
        )
    )
    if period is None:
        period = BillingUsagePeriod(
            id=str(uuid4()),
            subscription_id=sub.id,
            workspace_id=sub.workspace_id,
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
            included_limit=sub.included_workflows,
        )
        db.add(period)
    else:
        period.period_end = sub.current_period_end
        period.included_limit = sub.included_workflows
        period.included_used = 0
        period.credits_used = 0
        period.overage_used = 0
        period.overage_spend_cents = 0
    await db.flush()
    return period


def _paid_effectively(sub: BillingSubscription, now: datetime) -> bool:
    if sub.status not in ACTIVE_PAID_STATUSES:
        return False
    return not (sub.cancel_at_period_end and sub.current_period_end <= now)


async def _build_entitlements(
    db: AsyncSession,
    sub: BillingSubscription,
    catalog: dict[str, Any],
    usage: BillingUsagePeriod,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.utcnow()
    paid = _paid_effectively(sub, current)
    is_free_plan = sub.status == "free"
    free = catalog["free_plan"]
    free_inc = _free_included(catalog)

    if paid:
        limits = {
            "repository_slots": int(sub.included_repository_slots),
            "monitoring_frequency": sub.monitoring_frequency,
            "memory_agents": int(sub.included_memory_agents),
            "workflows_per_month": int(sub.included_workflows),
            "execution_infrastructure": sub.execution_infrastructure,
            "team_seats": int(sub.included_team_seats),
        }
        plan_name = sub.plan_name
        effective_source = "subscription"
        overage_enabled = bool(sub.overage_enabled)
        spend_cap = int(sub.monthly_spend_cap_cents)
    elif is_free_plan:
        limits = {
            "repository_slots": int(free_inc["repository_slots"]),
            "monitoring_frequency": str(free_inc["monitoring_frequency"]),
            "memory_agents": int(free_inc["memory_agents"]),
            "workflows_per_month": int(free_inc["workflow_limit"]),
            "execution_infrastructure": str(free_inc["execution_infrastructure"]),
            "team_seats": int(free_inc["team_seats"]),
        }
        plan_name = str(free["name"])
        effective_source = "free"
        overage_enabled = bool(sub.overage_enabled)
        spend_cap = int(sub.monthly_spend_cap_cents)
    else:
        # Cancelled / expired subscriptions fall back to free entitlements while
        # preserving purchased credits and historical billing records.
        limits = {
            "repository_slots": int(free_inc["repository_slots"]),
            "monitoring_frequency": str(free_inc["monitoring_frequency"]),
            "memory_agents": int(free_inc["memory_agents"]),
            "workflows_per_month": int(free_inc["workflow_limit"]),
            "execution_infrastructure": str(free_inc["execution_infrastructure"]),
            "team_seats": int(free_inc["team_seats"]),
        }
        plan_name = str(free["name"])
        effective_source = "free_fallback"
        overage_enabled = False
        spend_cap = int(free.get("monthly_spend_cap_cents", 0))

    workflow_limit = int(limits["workflows_per_month"])
    included_used = int(usage.included_used)
    credits_used = int(usage.credits_used)
    overage_used = int(usage.overage_used)
    overage_price = int(sub.overage_price_cents)
    version_payload = "|".join(
        str(part)
        for part in (
            sub.id,
            sub.updated_at.isoformat() if sub.updated_at else "",
            catalog.get("version", 1),
            plan_name,
            limits,
            overage_enabled,
            spend_cap,
            sub.credits_balance,
        )
    )
    version = hashlib.sha256(version_payload.encode("utf-8")).hexdigest()[:24]

    entitlements = {
        "workspace_id": sub.workspace_id,
        "subscription_id": sub.id,
        "version": version,
        "effective_source": effective_source,
        "effective_plan": {
            "name": plan_name,
            "status": sub.status,
            "billing_cycle": sub.billing_cycle,
            "is_paid": effective_source == "subscription",
            "recurring_price_cents": int(sub.recurring_price_cents),
            "currency": sub.currency,
        },
        "status": sub.status,
        "payment_status": sub.payment_status,
        "billing_cycle": sub.billing_cycle,
        "currency": sub.currency,
        "cancel_at_period_end": bool(sub.cancel_at_period_end),
        "current_period_start": sub.current_period_start,
        "current_period_end": sub.current_period_end,
        "catalog_version": int(catalog.get("version", 1)),
        "limits": limits,
        "usage": {
            "period_start": usage.period_start,
            "period_end": usage.period_end,
            "included_limit": workflow_limit,
            "included_used": included_used,
            "included_remaining": max(0, workflow_limit - included_used),
            "credits_used": credits_used,
            "overage_used": overage_used,
            "overage_spend_cents": int(usage.overage_spend_cents),
            "credits_balance": int(sub.credits_balance),
            "workflows_used_total": included_used + credits_used + overage_used,
        },
        "payg": {
            "overage_enabled": overage_enabled,
            "monthly_spend_cap_cents": spend_cap,
            "overage_spent_cents": int(usage.overage_spend_cents),
            "overage_remaining_cents": max(0, spend_cap - int(usage.overage_spend_cents)),
            "overage_price_cents": overage_price,
            "credit_unit_price_cents": overage_price,
            "credits_balance": int(sub.credits_balance),
        },
        "platforms": {
            "desktop": True,
            "web": True,
            "android": True,
            "all_included": True,
            "platform_charge_cents": 0,
            "note": (
                "Every paid subscription includes ORION Desktop, Web, and Android at no "
                "additional platform charge. Entitlements synchronize across devices."
            ),
        },
        "byok": {
            "required": True,
            "provider_keys_configured_by_user": True,
            "ai_token_costs_billed_separately": True,
            "note": (
                "AI provider API keys are supplied by you and AI token charges are paid "
                "directly to your provider; they are separate from ORION subscription charges."
            ),
        },
        "features": {
            "autonomous_workflows": True,
            "background_monitoring": limits["monitoring_frequency"],
            "shared_memory_agents": limits["memory_agents"],
            "cloud_execution": limits["execution_infrastructure"] in ("cloud", "hybrid"),
            "repository_slots": limits["repository_slots"],
            "team_seats": limits["team_seats"],
            "overage": overage_enabled,
        },
    }
    return entitlements


async def get_entitlements(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None = None,
    *,
    platform: str | None = None,
    device_id: str | None = None,
    record_sync: bool = False,
) -> dict[str, Any]:
    """Returns effective workspace entitlements and optionally records a platform sync."""
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    catalog = await get_catalog(db)
    usage = await ensure_usage_period(db, sub)
    entitlements = await _build_entitlements(db, sub, catalog, usage)
    if record_sync and platform:
        if platform not in ("desktop", "web", "android"):
            raise _error(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "INVALID_PLATFORM",
                "platform must be desktop, web, or android",
            )
        await record_entitlement_sync(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            platform=platform,
            device_id=device_id,
            entitlement_version=entitlements["version"],
        )
        await db.flush()
        entitlements["synced"] = {
            "platform": platform,
            "device_id": device_id or "",
            "synced_at": datetime.utcnow(),
        }
    return entitlements


async def record_entitlement_sync(
    db: AsyncSession,
    *,
    workspace_id: str,
    user_id: str | None,
    platform: str,
    device_id: str | None,
    entitlement_version: str,
) -> BillingEntitlementSync:
    device_key = device_id or ""
    row = await db.scalar(
        select(BillingEntitlementSync).where(
            BillingEntitlementSync.workspace_id == workspace_id,
            BillingEntitlementSync.platform == platform,
            BillingEntitlementSync.device_id == device_key,
        )
    )
    now = datetime.utcnow()
    if row is None:
        row = BillingEntitlementSync(
            id=str(uuid4()),
            workspace_id=workspace_id,
            user_id=user_id,
            platform=platform,
            device_id=device_key,
            entitlement_version=entitlement_version,
            last_synced_at=now,
        )
        db.add(row)
    else:
        row.user_id = user_id
        row.entitlement_version = entitlement_version
        row.last_synced_at = now
    await db.flush()
    return row


def _serialize_subscription(
    sub: BillingSubscription, catalog: dict[str, Any], usage: BillingUsagePeriod
) -> dict[str, Any]:
    config = sub.plan_config_json if isinstance(sub.plan_config_json, dict) else {}
    return {
        "id": sub.id,
        "workspace_id": sub.workspace_id,
        "plan_name": sub.plan_name,
        "status": sub.status,
        "billing_cycle": sub.billing_cycle,
        "currency": sub.currency,
        "recurring_price_cents": int(sub.recurring_price_cents),
        "effective_monthly_cents": int(config.get("effective_monthly_cents", 0)),
        "annual_discount_percent": float(sub.annual_discount_percent),
        "selection": config.get("selection", {}),
        "included_repository_slots": int(sub.included_repository_slots),
        "monitoring_frequency": sub.monitoring_frequency,
        "included_memory_agents": int(sub.included_memory_agents),
        "included_workflows": int(sub.included_workflows),
        "included_team_seats": int(sub.included_team_seats),
        "execution_infrastructure": sub.execution_infrastructure,
        "credits_balance": int(sub.credits_balance),
        "overage_enabled": bool(sub.overage_enabled),
        "monthly_spend_cap_cents": int(sub.monthly_spend_cap_cents),
        "overage_price_cents": int(sub.overage_price_cents),
        "payment_status": sub.payment_status,
        "cancel_at_period_end": bool(sub.cancel_at_period_end),
        "current_period_start": sub.current_period_start,
        "current_period_end": sub.current_period_end,
        "cancelled_at": sub.cancelled_at,
        "period_usage": {
            "included_limit": int(usage.included_limit),
            "included_used": int(usage.included_used),
            "credits_used": int(usage.credits_used),
            "overage_used": int(usage.overage_used),
            "overage_spend_cents": int(usage.overage_spend_cents),
        },
        "catalog_version": int(sub.catalog_version),
        "has_stripe_subscription": bool(sub.stripe_subscription_id),
    }


def _quote_payload(payload: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    try:
        return calculate_quote(
            catalog,
            repository_slots=int(payload["repository_slots"]),
            monitoring_frequency=str(payload["monitoring_frequency"]),
            memory_agents=int(payload["memory_agents"]),
            workflow_tier=str(payload["workflow_tier"]),
            execution_infrastructure=str(payload["execution_infrastructure"]),
            team_seats=int(payload["team_seats"]),
            billing_cycle=str(payload.get("billing_cycle", "monthly")),
            credits_to_purchase=int(payload.get("credits_to_purchase", 0) or 0),
            overage_enabled=bool(payload.get("overage_enabled", False)),
            monthly_spend_cap_cents=payload.get("monthly_spend_cap_cents"),
        )
    except (CatalogValidationError, KeyError, TypeError, ValueError) as exc:
        raise _validation_error(exc) from exc


async def quote_subscription(db: AsyncSession, payload: dict[str, Any]) -> dict[str, Any]:
    catalog = await get_catalog(db)
    return _quote_payload(payload, catalog)


def _apply_quote_to_subscription(
    sub: BillingSubscription,
    catalog: dict[str, Any],
    quote: dict[str, Any],
    *,
    catalog_version: int,
    overage_enabled: bool,
) -> None:
    selection = quote["selection"]
    allowances = quote["included_allowances"]
    workflow_tier = str(selection["workflow_tier"])
    sub.status = "active"
    sub.plan_name = _plan_name(catalog, workflow_tier, quote["billing_cycle"])
    sub.billing_cycle = quote["billing_cycle"]
    sub.currency = quote["currency"]
    sub.recurring_price_cents = int(quote["recurring_total_cents"])
    sub.annual_discount_percent = float(quote.get("annual_discount_percent", 0.0))
    sub.included_repository_slots = int(allowances["repository_slots"])
    sub.monitoring_frequency = str(allowances["monitoring_frequency"])
    sub.included_memory_agents = int(allowances["memory_agents"])
    sub.included_workflows = int(allowances["workflow_limit"])
    sub.included_team_seats = int(allowances["team_seats"])
    sub.execution_infrastructure = str(allowances["execution_infrastructure"])
    sub.overage_enabled = overage_enabled
    sub.monthly_spend_cap_cents = int(quote["payg"]["monthly_spend_cap_cents"])
    sub.overage_price_cents = int(quote["payg"]["workflow_credit_unit_price_cents"])
    sub.payment_status = "paid"
    sub.cancel_at_period_end = False
    sub.cancelled_at = None
    sub.catalog_version = catalog_version
    sub.plan_config_json = {
        "tier": workflow_tier,
        "selection": selection,
        "effective_monthly_cents": int(quote["effective_monthly_cents"]),
        "monthly_subtotal_cents": int(quote["monthly_subtotal_cents"]),
        "discount_cents": int(quote["discount_cents"]),
        "line_items": quote["line_items"],
    }


def _invoice_number(now: datetime) -> str:
    return f"INV-{now:%Y%m%d}-{uuid4().hex[:8].upper()}"


async def _create_paid_payment_and_invoice(
    db: AsyncSession,
    *,
    workspace_id: str,
    subscription_id: str | None,
    user_id: str | None,
    kind: str,
    amount_cents: int,
    currency: str,
    description: str,
    provider: str = "local",
    provider_ref: str | None = None,
    status_value: str = "paid",
    metadata: dict[str, Any] | None = None,
    line_items: list[dict[str, Any]] | None = None,
    period_start: datetime | None = None,
    period_end: datetime | None = None,
    failure_reason: str | None = None,
) -> tuple[BillingPayment, BillingInvoice | None]:
    now = datetime.utcnow()
    payment = BillingPayment(
        id=str(uuid4()),
        workspace_id=workspace_id,
        subscription_id=subscription_id,
        user_id=user_id,
        provider=provider,
        provider_ref=provider_ref or f"local_{uuid4().hex}",
        kind=kind,
        status=status_value,
        amount_cents=int(amount_cents),
        currency=currency,
        description=description,
        metadata_json=metadata or {},
        failure_reason=failure_reason,
        paid_at=now if status_value == "paid" else None,
    )
    db.add(payment)
    await db.flush()
    invoice: BillingInvoice | None = None
    if status_value == "paid":
        invoice = BillingInvoice(
            id=str(uuid4()),
            workspace_id=workspace_id,
            subscription_id=subscription_id,
            user_id=user_id,
            number=_invoice_number(now),
            status="paid",
            amount_cents=int(amount_cents),
            currency=currency,
            description=description,
            line_items_json=line_items
            or [{"description": description, "amount_cents": int(amount_cents)}],
            provider_invoice_id=provider_ref or payment.id,
            period_start=period_start,
            period_end=period_end,
            paid_at=now,
        )
        db.add(invoice)
        await db.flush()
    return payment, invoice


async def _add_ledger_event(
    db: AsyncSession,
    *,
    workspace_id: str,
    subscription_id: str,
    user_id: str | None,
    event_type: str,
    units: int = 0,
    amount_cents: int = 0,
    reference_type: str | None = None,
    reference_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> BillingUsageEvent:
    event = BillingUsageEvent(
        id=str(uuid4()),
        workspace_id=workspace_id,
        user_id=user_id,
        subscription_id=subscription_id,
        event_type=event_type,
        units=int(units),
        amount_cents=int(amount_cents),
        reference_type=reference_type,
        reference_id=reference_id,
        metadata_json=metadata or {},
    )
    db.add(event)
    await db.flush()
    return event


async def subscribe(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Creates/updates a subscription and starts checkout (Stripe or local dev checkout)."""
    settings = get_settings()
    catalog = await get_catalog(db)
    quote = _quote_payload(payload, catalog)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    cycle = quote["billing_cycle"]
    overage_enabled = bool(payload.get("overage_enabled", sub.overage_enabled))
    total = int(quote["recurring_total_cents"])
    now = datetime.utcnow()

    if total <= 0:
        # Explicit downgrade to the free plan.
        if sub.stripe_subscription_id and settings.stripe_is_configured():
            try:
                await cancel_stripe_subscription(sub.stripe_subscription_id, at_period_end=False)
            except PaymentGatewayError:
                logger.warning("Stripe cancellation failed during free downgrade")
        free = catalog["free_plan"]
        inc = _free_included(catalog)
        sub.status = "free"
        sub.plan_name = str(free["name"])
        sub.billing_cycle = "monthly"
        sub.currency = catalog["currency"]
        sub.recurring_price_cents = 0
        sub.annual_discount_percent = float(catalog["annual_discount_percent"])
        sub.included_repository_slots = int(inc["repository_slots"])
        sub.monitoring_frequency = str(inc["monitoring_frequency"])
        sub.included_memory_agents = int(inc["memory_agents"])
        sub.included_workflows = int(inc["workflow_limit"])
        sub.included_team_seats = int(inc["team_seats"])
        sub.execution_infrastructure = str(inc["execution_infrastructure"])
        sub.overage_enabled = overage_enabled
        sub.monthly_spend_cap_cents = int(quote["payg"]["monthly_spend_cap_cents"])
        sub.overage_price_cents = int(quote["payg"]["workflow_credit_unit_price_cents"])
        sub.payment_status = "not_required"
        sub.cancel_at_period_end = False
        sub.stripe_subscription_id = None
        sub.plan_config_json = {
            "tier": "free",
            "selection": {
                "repository_slots": int(inc["repository_slots"]),
                "monitoring_frequency": inc["monitoring_frequency"],
                "memory_agents": int(inc["memory_agents"]),
                "workflow_tier": "free",
                "execution_infrastructure": inc["execution_infrastructure"],
                "team_seats": int(inc["team_seats"]),
            },
            "effective_monthly_cents": 0,
        }
        sub.catalog_version = int(catalog.get("version", 1))
        usage = await _reset_period(db, sub, start=now)
        await _add_ledger_event(
            db,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            event_type="subscription.downgraded_to_free",
            metadata={"previous_plan": sub.plan_name},
        )
        await db.flush()
        entitlements = await _build_entitlements(db, sub, catalog, usage)
        return {
            "subscription": _serialize_subscription(sub, catalog, usage),
            "entitlements": entitlements,
            "checkout_required": False,
            "checkout_url": None,
            "payment": None,
            "invoice": None,
            "quote": quote,
        }

    # No-op save when the exact same paid plan is already active; still update PAYG controls.
    same_plan = (
        _paid_effectively(sub, now)
        and sub.billing_cycle == cycle
        and _subscription_selection(sub) == quote["selection"]
        and int(sub.recurring_price_cents) == total
    )
    if same_plan:
        sub.overage_enabled = overage_enabled
        sub.monthly_spend_cap_cents = int(quote["payg"]["monthly_spend_cap_cents"])
        sub.overage_price_cents = int(quote["payg"]["workflow_credit_unit_price_cents"])
        usage = await ensure_usage_period(db, sub)
        await _add_ledger_event(
            db,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            event_type="subscription.updated",
            metadata={"plan_name": sub.plan_name, "payg_only": True},
        )
        await db.flush()
        entitlements = await _build_entitlements(db, sub, catalog, usage)
        return {
            "subscription": _serialize_subscription(sub, catalog, usage),
            "entitlements": entitlements,
            "checkout_required": False,
            "checkout_url": None,
            "payment": None,
            "invoice": None,
            "quote": quote,
        }

    stripe_configured = settings.stripe_is_configured()
    local_allowed = settings.local_billing_enabled()
    if not stripe_configured and not local_allowed:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "BILLING_NOT_CONFIGURED",
            "Billing is not configured on this deployment. Configure Stripe keys to accept payments.",
        )

    plan_name = _plan_name(catalog, str(quote["selection"]["workflow_tier"]), cycle)

    if stripe_configured:
        payment_id = str(uuid4())
        metadata = {
            "workspace_id": workspace_id,
            "subscription_id": sub.id,
            "user_id": user_id or "",
            "billing_cycle": cycle,
            "selection_json": json.dumps(quote["selection"]),
            "overage_enabled": "true" if overage_enabled else "false",
            "monthly_spend_cap_cents": str(quote["payg"]["monthly_spend_cap_cents"]),
            "plan_name": plan_name,
            "payment_id": payment_id,
        }
        try:
            session = await create_stripe_checkout_session(
                amount_cents=total,
                currency=quote["currency"],
                kind="subscription",
                description=plan_name,
                recurring_interval="year" if cycle == "yearly" else "month",
                metadata=metadata,
                customer_id=sub.stripe_customer_id,
                success_url=f"{settings.web_base_url.rstrip('/')}/billing?checkout=success",
                cancel_url=f"{settings.web_base_url.rstrip('/')}/billing?checkout=cancelled",
            )
        except PaymentGatewayError as exc:
            raise _error(exc.status_code, "PAYMENT_GATEWAY_ERROR", str(exc)) from exc
        payment = BillingPayment(
            id=payment_id,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            provider="stripe",
            provider_ref=str(session.get("id") or ""),
            kind="subscription",
            status="pending",
            amount_cents=total,
            currency=quote["currency"],
            description=plan_name,
            metadata_json={
                "selection": quote["selection"],
                "billing_cycle": cycle,
                "overage_enabled": overage_enabled,
                "monthly_spend_cap_cents": int(quote["payg"]["monthly_spend_cap_cents"]),
                "plan_name": plan_name,
                "quote": quote,
            },
        )
        db.add(payment)
        sub.payment_status = "pending"
        await db.flush()
        return {
            "subscription": _serialize_subscription(sub, catalog, await ensure_usage_period(db, sub)),
            "checkout_required": True,
            "checkout_url": session.get("url"),
            "payment": _serialize_payment(payment),
            "invoice": None,
            "quote": quote,
        }

    # Local development/test checkout: immediately settle the payment and grant entitlements.
    _apply_quote_to_subscription(
        sub,
        catalog,
        quote,
        catalog_version=int(catalog.get("version", 1)),
        overage_enabled=overage_enabled,
    )
    usage = await _reset_period(db, sub, start=now)
    payment, invoice = await _create_paid_payment_and_invoice(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        kind="subscription",
        amount_cents=total,
        currency=quote["currency"],
        description=plan_name,
        provider="local",
        metadata={"selection": quote["selection"], "billing_cycle": cycle},
        line_items=quote["line_items"],
        period_start=sub.current_period_start,
        period_end=sub.current_period_end,
    )
    await _add_ledger_event(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="subscription.activated",
        amount_cents=total,
        reference_type="invoice",
        reference_id=invoice.id if invoice else None,
        metadata={"plan_name": plan_name, "billing_cycle": cycle},
    )
    await db.flush()
    entitlements = await _build_entitlements(db, sub, catalog, usage)
    return {
        "subscription": _serialize_subscription(sub, catalog, usage),
        "entitlements": entitlements,
        "checkout_required": False,
        "checkout_url": None,
        "payment": _serialize_payment(payment),
        "invoice": _serialize_invoice(invoice) if invoice else None,
        "quote": quote,
    }


def _serialize_payment(payment: BillingPayment) -> dict[str, Any]:
    return {
        "id": payment.id,
        "workspace_id": payment.workspace_id,
        "subscription_id": payment.subscription_id,
        "provider": payment.provider,
        "provider_ref": payment.provider_ref,
        "kind": payment.kind,
        "status": payment.status,
        "amount_cents": int(payment.amount_cents),
        "currency": payment.currency,
        "description": payment.description,
        "failure_reason": payment.failure_reason,
        "paid_at": payment.paid_at,
        "created_at": payment.created_at,
    }


def _serialize_invoice(invoice: BillingInvoice) -> dict[str, Any]:
    return {
        "id": invoice.id,
        "workspace_id": invoice.workspace_id,
        "subscription_id": invoice.subscription_id,
        "number": invoice.number,
        "status": invoice.status,
        "amount_cents": int(invoice.amount_cents),
        "currency": invoice.currency,
        "description": invoice.description,
        "line_items": invoice.line_items_json or [],
        "period_start": invoice.period_start,
        "period_end": invoice.period_end,
        "due_at": invoice.due_at,
        "paid_at": invoice.paid_at,
        "created_at": invoice.created_at,
    }


async def update_payg(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None,
    *,
    overage_enabled: bool | None = None,
    monthly_spend_cap_cents: int | None = None,
) -> dict[str, Any]:
    catalog = await get_catalog(db)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    payg = catalog["payg"]
    new_cap = sub.monthly_spend_cap_cents if monthly_spend_cap_cents is None else int(monthly_spend_cap_cents)
    if new_cap < int(payg["min_spend_cap_cents"]) or new_cap > int(payg["max_spend_cap_cents"]):
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_SPEND_CAP",
            f"monthly_spend_cap_cents must be between {payg['min_spend_cap_cents']} and {payg['max_spend_cap_cents']}",
        )
    sub.overage_enabled = sub.overage_enabled if overage_enabled is None else bool(overage_enabled)
    sub.monthly_spend_cap_cents = new_cap
    await _add_ledger_event(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="payg.settings_updated",
        metadata={
            "overage_enabled": sub.overage_enabled,
            "monthly_spend_cap_cents": sub.monthly_spend_cap_cents,
        },
    )
    await db.flush()
    usage = await ensure_usage_period(db, sub)
    entitlements = await _build_entitlements(db, sub, catalog, usage)
    return {
        "subscription": _serialize_subscription(sub, catalog, usage),
        "entitlements": entitlements,
    }


async def purchase_credits(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None,
    *,
    credit_count: int,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    catalog = await get_catalog(db)
    payg = catalog["payg"]
    if credit_count < int(payg["min_credits"]) or credit_count > int(payg["max_credits"]):
        raise _error(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_CREDIT_QUANTITY",
            f"credits must be between {payg['min_credits']} and {payg['max_credits']}",
        )
    if idempotency_key:
        existing = await db.scalar(
            select(BillingPayment).where(
                BillingPayment.workspace_id == workspace_id,
                BillingPayment.idempotency_key == idempotency_key,
            )
        )
        if existing is not None:
            sub = await get_or_create_subscription(db, workspace_id, user_id)
            usage = await ensure_usage_period(db, sub)
            return {
                "payment": _serialize_payment(existing),
                "checkout_required": existing.status == "pending",
                "checkout_url": (existing.metadata_json or {}).get("checkout_url"),
                "credits": credit_count,
                "credits_cost_cents": existing.amount_cents,
                "credits_balance": int(sub.credits_balance),
                "entitlements": await _build_entitlements(db, sub, catalog, usage),
            }

    sub = await get_or_create_subscription(db, workspace_id, user_id)
    usage = await ensure_usage_period(db, sub)
    unit_price = int(payg["workflow_credit_unit_price_cents"])
    total = credit_count * unit_price
    description = f"{credit_count} ORION workflow credits"
    metadata_common = {
        "workspace_id": workspace_id,
        "subscription_id": sub.id,
        "user_id": user_id or "",
        "credits": credit_count,
        "credits_cost_cents": total,
    }
    stripe_configured = settings.stripe_is_configured()
    local_allowed = settings.local_billing_enabled()
    if not stripe_configured and not local_allowed:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "BILLING_NOT_CONFIGURED",
            "Billing is not configured on this deployment. Configure Stripe keys to accept payments.",
        )

    if stripe_configured:
        payment_id = str(uuid4())
        metadata = {**metadata_common, "payment_id": payment_id}
        metadata = {key: str(value) for key, value in metadata.items()}
        try:
            session = await create_stripe_checkout_session(
                amount_cents=total,
                currency=catalog["currency"],
                kind="credits",
                description=description,
                quantity=1,
                recurring_interval=None,
                metadata=metadata,
                customer_id=sub.stripe_customer_id,
                success_url=f"{settings.web_base_url.rstrip('/')}/billing?checkout=success&kind=credits",
                cancel_url=f"{settings.web_base_url.rstrip('/')}/billing?checkout=cancelled&kind=credits",
            )
        except PaymentGatewayError as exc:
            raise _error(exc.status_code, "PAYMENT_GATEWAY_ERROR", str(exc)) from exc
        payment = BillingPayment(
            id=payment_id,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            provider="stripe",
            provider_ref=str(session.get("id") or ""),
            idempotency_key=idempotency_key,
            kind="credits",
            status="pending",
            amount_cents=total,
            currency=catalog["currency"],
            description=description,
            metadata_json={
                "credits": credit_count,
                "credits_cost_cents": total,
                "checkout_url": session.get("url"),
            },
        )
        db.add(payment)
        await db.flush()
        return {
            "payment": _serialize_payment(payment),
            "checkout_required": True,
            "checkout_url": session.get("url"),
            "credits": credit_count,
            "credits_cost_cents": total,
            "credits_balance": int(sub.credits_balance),
            "entitlements": await _build_entitlements(db, sub, catalog, usage),
        }

    payment, invoice = await _create_paid_payment_and_invoice(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        kind="credits",
        amount_cents=total,
        currency=catalog["currency"],
        description=description,
        provider="local",
        metadata={"credits": credit_count},
        line_items=[
            {
                "description": description,
                "quantity": credit_count,
                "unit_price_cents": unit_price,
                "amount_cents": total,
            }
        ],
    )
    if idempotency_key:
        payment.idempotency_key = idempotency_key
    new_balance = await _grant_credits(
        db,
        sub,
        credit_count=credit_count,
        user_id=user_id,
        amount_cents=total,
        reference_id=payment.id,
    )
    await db.flush()
    return {
        "payment": _serialize_payment(payment),
        "invoice": _serialize_invoice(invoice) if invoice else None,
        "checkout_required": False,
        "checkout_url": None,
        "credits": credit_count,
        "credits_cost_cents": total,
        "credits_balance": new_balance,
        "entitlements": await _build_entitlements(db, sub, catalog, usage),
    }


async def _grant_credits(
    db: AsyncSession,
    sub: BillingSubscription,
    *,
    credit_count: int,
    user_id: str | None,
    amount_cents: int,
    reference_id: str | None,
) -> int:
    result = await db.execute(
        sa_update(BillingSubscription)
        .where(BillingSubscription.id == sub.id)
        .values(credits_balance=BillingSubscription.credits_balance + int(credit_count))
        .returning(BillingSubscription.credits_balance)
        .execution_options(synchronize_session=False)
    )
    new_balance = int(result.scalar_one())
    sub.credits_balance = new_balance
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="credits.purchased",
        units=int(credit_count),
        amount_cents=int(amount_cents),
        reference_type="payment",
        reference_id=reference_id,
        metadata={"credits_balance": new_balance},
    )
    await db.flush()
    return new_balance


async def _release_credit_refund(
    db: AsyncSession,
    sub: BillingSubscription,
    *,
    credit_count: int,
    user_id: str | None,
    reference_id: str | None,
) -> None:
    """Deducts credits for a refunded purchase without allowing a negative balance."""
    current = int(sub.credits_balance)
    deduct = min(current, max(0, int(credit_count)))
    if deduct:
        result = await db.execute(
            sa_update(BillingSubscription)
            .where(
                BillingSubscription.id == sub.id,
                BillingSubscription.credits_balance >= deduct,
            )
            .values(credits_balance=BillingSubscription.credits_balance - deduct)
            .returning(BillingSubscription.credits_balance)
            .execution_options(synchronize_session=False)
        )
        row = result.scalar_one_or_none()
        if row is not None:
            sub.credits_balance = int(row)
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="credits.refunded",
        units=-deduct,
        reference_type="refund",
        reference_id=reference_id,
    )


async def reserve_workflow_quota(
    db: AsyncSession,
    *,
    workspace_id: str,
    user_id: str | None = None,
    reference_type: str = "workflow",
    reference_id: str | None = None,
    idempotency_key: str | None = None,
    units: int = 1,
) -> BillingUsageReservation | None:
    """Atomically reserves workflow quota using included, credit, then capped overage pools.

    Returns ``None`` for legacy internal contexts whose synthetic workspace does not exist.
    Raises HTTP 402 with a stable error code when quota or the spending cap is exhausted.
    """
    if units <= 0:
        raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_UNITS", "units must be positive")
    workspace_exists = await db.scalar(select(Workspace.id).where(Workspace.id == workspace_id))
    if not workspace_exists:
        return None
    if idempotency_key:
        existing = await db.scalar(
            select(BillingUsageReservation).where(
                BillingUsageReservation.idempotency_key == idempotency_key
            )
        )
        if existing is not None:
            return existing

    now = datetime.utcnow()
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    # Serialize concurrent reservations on supporting databases.
    await db.execute(
        select(BillingSubscription.id)
        .where(BillingSubscription.id == sub.id)
        .with_for_update()
    )
    await db.refresh(sub)
    catalog = await get_catalog(db)
    usage = await ensure_usage_period(db, sub, now=now)
    await db.execute(
        select(BillingUsagePeriod.id)
        .where(BillingUsagePeriod.id == usage.id)
        .with_for_update()
    )
    await db.refresh(usage)
    entitlements = await _build_entitlements(db, sub, catalog, usage, now=now)
    included_limit = int(entitlements["limits"]["workflows_per_month"])
    credits_balance = int(sub.credits_balance)
    spend_cap = int(entitlements["payg"]["monthly_spend_cap_cents"])
    overage_enabled = bool(entitlements["payg"]["overage_enabled"])
    overage_price = int(sub.overage_price_cents)

    included_available = max(0, included_limit - int(usage.included_used))
    alloc_included = min(units, included_available)
    remaining = units - alloc_included
    alloc_credits = min(remaining, max(0, credits_balance))
    remaining -= alloc_credits
    alloc_overage = remaining

    if alloc_overage > 0:
        if not overage_enabled:
            raise _error(
                status.HTTP_402_PAYMENT_REQUIRED,
                "WORKFLOW_QUOTA_EXCEEDED",
                (
                    "Monthly autonomous workflow allowance exceeded. Purchase workflow credits "
                    "or enable pay-as-you-go overage with a spending cap."
                ),
                included_limit=included_limit,
                included_used=int(usage.included_used),
                credits_balance=credits_balance,
                remaining=0,
            )
        overage_cost = alloc_overage * overage_price
        if int(usage.overage_spend_cents) + overage_cost > spend_cap:
            raise _error(
                status.HTTP_402_PAYMENT_REQUIRED,
                "MONTHLY_SPEND_CAP_REACHED",
                (
                    "This workflow would exceed the authorized monthly pay-as-you-go spending cap. "
                    "Increase the cap or purchase workflow credits."
                ),
                monthly_spend_cap_cents=spend_cap,
                overage_spent_cents=int(usage.overage_spend_cents),
                requested_overage_cents=overage_cost,
            )
    else:
        overage_cost = 0

    # Conditional SQL updates guarantee counters never cross authorized limits.
    if alloc_included:
        result = await db.execute(
            sa_update(BillingUsagePeriod)
            .where(
                BillingUsagePeriod.id == usage.id,
                BillingUsagePeriod.included_used + alloc_included <= included_limit,
            )
            .values(
                included_used=BillingUsagePeriod.included_used + alloc_included,
                included_limit=included_limit,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise _error(
                status.HTTP_409_CONFLICT,
                "QUOTA_CONFLICT",
                "Quota reservation conflicted with a concurrent request. Please retry.",
            )
        usage.included_used = int(usage.included_used) + alloc_included
        usage.included_limit = included_limit
    if alloc_credits:
        result = await db.execute(
            sa_update(BillingSubscription)
            .where(
                BillingSubscription.id == sub.id,
                BillingSubscription.credits_balance >= alloc_credits,
            )
            .values(credits_balance=BillingSubscription.credits_balance - alloc_credits)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise _error(
                status.HTTP_409_CONFLICT,
                "QUOTA_CONFLICT",
                "Credit balance changed during reservation. Please retry.",
            )
        sub.credits_balance = credits_balance - alloc_credits
        result = await db.execute(
            sa_update(BillingUsagePeriod)
            .where(BillingUsagePeriod.id == usage.id)
            .values(credits_used=BillingUsagePeriod.credits_used + alloc_credits, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        usage.credits_used = int(usage.credits_used) + alloc_credits
    if alloc_overage:
        result = await db.execute(
            sa_update(BillingUsagePeriod)
            .where(
                BillingUsagePeriod.id == usage.id,
                BillingUsagePeriod.overage_spend_cents + overage_cost <= spend_cap,
            )
            .values(
                overage_used=BillingUsagePeriod.overage_used + alloc_overage,
                overage_spend_cents=BillingUsagePeriod.overage_spend_cents + overage_cost,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise _error(
                status.HTTP_402_PAYMENT_REQUIRED,
                "MONTHLY_SPEND_CAP_REACHED",
                "This workflow would exceed the authorized monthly pay-as-you-go spending cap.",
                monthly_spend_cap_cents=spend_cap,
                overage_spent_cents=int(usage.overage_spend_cents),
                requested_overage_cents=overage_cost,
            )
        usage.overage_used = int(usage.overage_used) + alloc_overage
        usage.overage_spend_cents = int(usage.overage_spend_cents) + overage_cost

    reservation = BillingUsageReservation(
        id=str(uuid4()),
        subscription_id=sub.id,
        usage_period_id=usage.id,
        workspace_id=workspace_id,
        reference_type=reference_type,
        reference_id=reference_id,
        idempotency_key=idempotency_key,
        units=units,
        included_units=alloc_included,
        credit_units=alloc_credits,
        overage_units=alloc_overage,
        overage_amount_cents=overage_cost,
        status="reserved",
    )
    db.add(reservation)
    await _add_ledger_event(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="workflow.reserved",
        units=units,
        amount_cents=overage_cost,
        reference_type=reference_type,
        reference_id=reference_id,
        metadata={
            "included_units": alloc_included,
            "credit_units": alloc_credits,
            "overage_units": alloc_overage,
            "reservation_id": reservation.id,
        },
    )
    await db.flush()
    return reservation


async def release_reservation(
    db: AsyncSession,
    reservation_id: str,
    *,
    reason: str | None = None,
) -> BillingUsageReservation | None:
    reservation = await db.get(BillingUsageReservation, reservation_id)
    if reservation is None:
        return None
    if reservation.status != "reserved":
        return reservation
    sub = await db.get(BillingSubscription, reservation.subscription_id)
    usage = await db.get(BillingUsagePeriod, reservation.usage_period_id)
    if sub is None or usage is None:
        reservation.status = "released"
        reservation.finalized_at = datetime.utcnow()
        return reservation
    await db.execute(
        select(BillingUsageReservation.id)
        .where(BillingUsageReservation.id == reservation.id)
        .with_for_update()
    )
    now = datetime.utcnow()
    if reservation.included_units:
        usage.included_used = max(0, int(usage.included_used) - int(reservation.included_units))
    if reservation.credit_units:
        usage.credits_used = max(0, int(usage.credits_used) - int(reservation.credit_units))
        result = await db.execute(
            sa_update(BillingSubscription)
            .where(BillingSubscription.id == sub.id)
            .values(credits_balance=BillingSubscription.credits_balance + int(reservation.credit_units))
            .returning(BillingSubscription.credits_balance)
            .execution_options(synchronize_session=False)
        )
        sub.credits_balance = int(result.scalar_one())
    if reservation.overage_units:
        usage.overage_used = max(0, int(usage.overage_used) - int(reservation.overage_units))
        usage.overage_spend_cents = max(
            0, int(usage.overage_spend_cents) - int(reservation.overage_amount_cents)
        )
    usage.updated_at = now
    reservation.status = "released"
    reservation.finalized_at = now
    await _add_ledger_event(
        db,
        workspace_id=reservation.workspace_id,
        subscription_id=reservation.subscription_id,
        user_id=None,
        event_type="workflow.released",
        units=-int(reservation.units),
        reference_type=reservation.reference_type,
        reference_id=reservation.reference_id,
        metadata={"reservation_id": reservation.id, "reason": reason or ""},
    )
    await db.flush()
    return reservation


async def release_reservations_for_reference(
    db: AsyncSession,
    *,
    reference_type: str,
    reference_id: str,
    reason: str | None = None,
) -> int:
    rows = (
        await db.scalars(
            select(BillingUsageReservation).where(
                BillingUsageReservation.reference_type == reference_type,
                BillingUsageReservation.reference_id == reference_id,
                BillingUsageReservation.status == "reserved",
            )
        )
    ).all()
    released = 0
    for reservation in rows:
        result = await release_reservation(db, reservation.id, reason=reason)
        if result is not None:
            released += 1
    return released


async def enforce_repository_slot_limit(
    db: AsyncSession,
    *,
    workspace_id: str,
    user_id: str | None = None,
    exclude_repo_id: str | None = None,
) -> None:
    workspace_exists = await db.scalar(select(Workspace.id).where(Workspace.id == workspace_id))
    if not workspace_exists:
        return
    entitlements = await get_entitlements(db, workspace_id, user_id)
    limit = int(entitlements["limits"]["repository_slots"])
    stmt = select(func.count(Repository.id)).where(
        Repository.workspace_id == workspace_id,
        Repository.enabled.is_(True),
    )
    if exclude_repo_id:
        stmt = stmt.where(Repository.id != exclude_repo_id)
    enabled_count = int(await db.scalar(stmt) or 0)
    if enabled_count >= limit:
        raise _error(
            status.HTTP_402_PAYMENT_REQUIRED,
            "REPOSITORY_SLOT_LIMIT_REACHED",
            (
                f"Your plan includes {limit} enabled repository slot(s). Upgrade your subscription "
                "to enable more repositories."
            ),
            repository_slots_limit=limit,
            enabled_repositories=enabled_count,
        )


async def enforce_team_seat_limit(
    db: AsyncSession,
    *,
    workspace_id: str,
    user_id: str | None = None,
    additional_seats: int = 1,
) -> None:
    workspace_exists = await db.scalar(select(Workspace.id).where(Workspace.id == workspace_id))
    if not workspace_exists:
        return
    entitlements = await get_entitlements(db, workspace_id, user_id)
    limit = int(entitlements["limits"]["team_seats"])
    current = int(
        await db.scalar(
            select(func.count(WorkspaceMember.id)).where(
                WorkspaceMember.workspace_id == workspace_id
            )
        )
        or 0
    )
    if current + additional_seats > limit:
        raise _error(
            status.HTTP_402_PAYMENT_REQUIRED,
            "TEAM_SEAT_LIMIT_REACHED",
            f"Your plan includes {limit} team seat(s). Upgrade to add more members.",
            team_seats_limit=limit,
            current_members=current,
        )


async def cancel_subscription(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None,
    *,
    at_period_end: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    catalog = await get_catalog(db)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    now = datetime.utcnow()
    if sub.status == "free":
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "NO_ACTIVE_SUBSCRIPTION",
            "There is no paid subscription to cancel.",
        )
    if sub.status == "cancelled":
        usage = await ensure_usage_period(db, sub)
        return {
            "subscription": _serialize_subscription(sub, catalog, usage),
            "entitlements": await _build_entitlements(db, sub, catalog, usage),
        }
    if at_period_end:
        if settings.stripe_is_configured() and sub.stripe_subscription_id:
            try:
                await cancel_stripe_subscription(sub.stripe_subscription_id, at_period_end=True)
            except PaymentGatewayError as exc:
                raise _error(exc.status_code, "PAYMENT_GATEWAY_ERROR", str(exc)) from exc
        sub.cancel_at_period_end = True
        await _add_ledger_event(
            db,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            event_type="subscription.cancel_scheduled",
            metadata={"current_period_end": sub.current_period_end.isoformat()},
        )
    else:
        if settings.stripe_is_configured() and sub.stripe_subscription_id:
            try:
                await cancel_stripe_subscription(sub.stripe_subscription_id, at_period_end=False)
            except PaymentGatewayError as exc:
                raise _error(exc.status_code, "PAYMENT_GATEWAY_ERROR", str(exc)) from exc
        sub.status = "cancelled"
        sub.cancel_at_period_end = False
        sub.cancelled_at = now
        sub.payment_status = "cancelled"
        free_limit = int(catalog["free_plan"]["included"]["workflow_limit"])
        period = await ensure_usage_period(db, sub, now=now)
        period.included_limit = free_limit
        await _add_ledger_event(
            db,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=user_id,
            event_type="subscription.cancelled",
            metadata={"plan_name": sub.plan_name},
        )
    await db.flush()
    usage = await ensure_usage_period(db, sub)
    return {
        "subscription": _serialize_subscription(sub, catalog, usage),
        "entitlements": await _build_entitlements(db, sub, catalog, usage),
    }


async def resume_subscription(
    db: AsyncSession,
    workspace_id: str,
    user_id: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    catalog = await get_catalog(db)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    if not sub.cancel_at_period_end and sub.status != "cancelled":
        usage = await ensure_usage_period(db, sub)
        return {
            "subscription": _serialize_subscription(sub, catalog, usage),
            "entitlements": await _build_entitlements(db, sub, catalog, usage),
        }
    if sub.status == "cancelled" and not sub.cancel_at_period_end:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "SUBSCRIPTION_CANCELLED",
            "This subscription was cancelled immediately. Choose a plan to resubscribe.",
        )
    if settings.stripe_is_configured() and sub.stripe_subscription_id:
        from orion_api.services.billing_gateway import _stripe_post

        try:
            await _stripe_post(
                f"/v1/subscriptions/{sub.stripe_subscription_id}",
                {"cancel_at_period_end": False},
            )
        except PaymentGatewayError as exc:
            raise _error(exc.status_code, "PAYMENT_GATEWAY_ERROR", str(exc)) from exc
    sub.cancel_at_period_end = False
    await _add_ledger_event(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=user_id,
        event_type="subscription.resumed",
    )
    await db.flush()
    usage = await ensure_usage_period(db, sub)
    return {
        "subscription": _serialize_subscription(sub, catalog, usage),
        "entitlements": await _build_entitlements(db, sub, catalog, usage),
    }


async def get_billing_overview(
    db: AsyncSession, workspace_id: str, user_id: str | None
) -> dict[str, Any]:
    catalog = await get_catalog(db)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    usage = await ensure_usage_period(db, sub)
    entitlements = await _build_entitlements(db, sub, catalog, usage)
    events = (
        await db.scalars(
            select(BillingUsageEvent)
            .where(BillingUsageEvent.workspace_id == workspace_id)
            .order_by(desc(BillingUsageEvent.created_at))
            .limit(50)
        )
    ).all()
    payments = (
        await db.scalars(
            select(BillingPayment)
            .where(BillingPayment.workspace_id == workspace_id)
            .order_by(desc(BillingPayment.created_at))
            .limit(25)
        )
    ).all()
    invoices = (
        await db.scalars(
            select(BillingInvoice)
            .where(BillingInvoice.workspace_id == workspace_id)
            .order_by(desc(BillingInvoice.created_at))
            .limit(25)
        )
    ).all()
    latest_payment = payments[0] if payments else None
    return {
        "workspace_id": workspace_id,
        "catalog": catalog,
        "subscription": _serialize_subscription(sub, catalog, usage),
        "entitlements": entitlements,
        "usage": entitlements["usage"],
        "payg": entitlements["payg"],
        "events": [
            {
                "id": event.id,
                "event_type": event.event_type,
                "units": event.units,
                "amount_cents": event.amount_cents,
                "reference_type": event.reference_type,
                "reference_id": event.reference_id,
                "created_at": event.created_at,
            }
            for event in events
        ],
        "payments": [_serialize_payment(payment) for payment in payments],
        "invoices": [_serialize_invoice(invoice) for invoice in invoices],
        "payment_status": {
            "subscription_status": sub.status,
            "payment_status": sub.payment_status,
            "latest_payment_status": latest_payment.status if latest_payment else None,
            "latest_payment_at": latest_payment.created_at if latest_payment else None,
            "stripe_configured": get_settings().stripe_is_configured(),
            "local_checkout_available": get_settings().local_billing_enabled(),
        },
    }


async def get_usage_history(
    db: AsyncSession, workspace_id: str, user_id: str | None
) -> dict[str, Any]:
    await get_catalog(db)
    sub = await get_or_create_subscription(db, workspace_id, user_id)
    await ensure_usage_period(db, sub)
    periods = (
        await db.scalars(
            select(BillingUsagePeriod)
            .where(BillingUsagePeriod.workspace_id == workspace_id)
            .order_by(desc(BillingUsagePeriod.period_start))
            .limit(24)
        )
    ).all()
    entitlements = await get_entitlements(db, workspace_id, user_id)
    return {
        "workspace_id": workspace_id,
        "current": entitlements["usage"],
        "periods": [
            {
                "id": period.id,
                "period_start": period.period_start,
                "period_end": period.period_end,
                "included_limit": int(period.included_limit),
                "included_used": int(period.included_used),
                "credits_used": int(period.credits_used),
                "overage_used": int(period.overage_used),
                "overage_spend_cents": int(period.overage_spend_cents),
            }
            for period in periods
        ],
    }


async def list_invoices(
    db: AsyncSession, workspace_id: str, user_id: str | None
) -> list[dict[str, Any]]:
    await get_or_create_subscription(db, workspace_id, user_id)
    rows = (
        await db.scalars(
            select(BillingInvoice)
            .where(BillingInvoice.workspace_id == workspace_id)
            .order_by(desc(BillingInvoice.created_at))
            .limit(100)
        )
    ).all()
    return [_serialize_invoice(row) for row in rows]


async def get_invoice_document(
    db: AsyncSession, workspace_id: str, user_id: str | None, invoice_id: str
) -> str:
    await get_or_create_subscription(db, workspace_id, user_id)
    invoice = await db.scalar(
        select(BillingInvoice).where(
            BillingInvoice.id == invoice_id,
            BillingInvoice.workspace_id == workspace_id,
        )
    )
    if invoice is None:
        raise _error(status.HTTP_404_NOT_FOUND, "INVOICE_NOT_FOUND", "Invoice not found")
    amount = f"{(invoice.amount_cents / 100):.2f}"
    lines = [
        "ORION Subscription & Billing Invoice",
        f"Invoice: {invoice.number}",
        f"Status: {invoice.status}",
        f"Description: {invoice.description}",
        f"Amount: {invoice.currency} {amount}",
        f"Created: {invoice.created_at.isoformat()}",
        f"Paid: {invoice.paid_at.isoformat() if invoice.paid_at else 'Not paid'}",
        "",
        "Line items:",
    ]
    for item in invoice.line_items_json or []:
        label = item.get("label") or item.get("description") or item.get("id") or "Item"
        cents = int(item.get("amount_cents") or item.get("monthly_amount_cents") or 0)
        lines.append(f"  - {label}: {invoice.currency} {(cents / 100):.2f}")
    lines.extend(
        [
            "",
            "AI provider API usage (BYOK) is billed directly by your chosen model provider and",
            "is not included in this ORION invoice.",
        ]
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Payment gateway webhooks
# ---------------------------------------------------------------------------


async def process_stripe_webhook(
    db: AsyncSession,
    raw_body: bytes,
    signature_header: str | None,
) -> dict[str, Any]:
    settings = get_settings()
    secret = (settings.stripe_webhook_secret or "").strip()
    if not secret:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "BILLING_WEBHOOK_UNAVAILABLE",
            "Stripe webhooks are unavailable until administrator setup is complete.",
        )
    if not verify_stripe_signature(raw_body, signature_header, secret):
        raise _error(
            status.HTTP_401_UNAUTHORIZED,
            "INVALID_SIGNATURE",
            "Invalid or missing Stripe webhook signature",
        )
    try:
        event = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise _error(
            status.HTTP_400_BAD_REQUEST, "INVALID_PAYLOAD", "Malformed webhook JSON payload"
        ) from exc
    if not isinstance(event, dict):
        raise _error(status.HTTP_400_BAD_REQUEST, "INVALID_PAYLOAD", "Webhook payload must be an object")
    event_id = str(event.get("id") or "")
    event_type = str(event.get("type") or "")
    if not event_id or not event_type:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "INVALID_PAYLOAD",
            "Webhook event must include id and type",
        )
    existing = await db.scalar(
        select(BillingWebhookEvent).where(
            BillingWebhookEvent.provider == "stripe",
            BillingWebhookEvent.event_id == event_id,
        )
    )
    if existing is not None:
        return {
            "received": True,
            "duplicate": True,
            "event_id": event_id,
            "event_type": existing.event_type,
            "status": existing.status,
        }
    digest = hashlib.sha256(raw_body).hexdigest()
    now = datetime.utcnow()
    record = BillingWebhookEvent(
        id=str(uuid4()),
        provider="stripe",
        event_id=event_id,
        event_type=event_type,
        payload_digest=digest,
        status="processing",
        received_at=now,
    )
    db.add(record)
    await db.flush()
    obj = event.get("data", {}).get("object", {})
    if not isinstance(obj, dict):
        obj = {}
    try:
        await _dispatch_stripe_event(db, event_type, obj)
    except HTTPException:
        raise
    except Exception as exc:  # pragma: no cover - defensive persistence of handler failure
        logger.exception("Stripe webhook handler failed for %s", event_type)
        record.status = "failed"
        record.error = str(exc)[:500]
        record.processed_at = datetime.utcnow()
        await db.flush()
        raise _error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "WEBHOOK_PROCESSING_FAILED",
            "Webhook processing failed",
        ) from exc
    record.status = "processed"
    record.processed_at = datetime.utcnow()
    await db.flush()
    return {
        "received": True,
        "duplicate": False,
        "event_id": event_id,
        "event_type": event_type,
        "status": record.status,
    }


async def _dispatch_stripe_event(
    db: AsyncSession, event_type: str, obj: dict[str, Any]
) -> None:
    if event_type == "checkout.session.completed":
        await _handle_checkout_completed(db, obj)
    elif event_type in ("invoice.paid", "invoice.payment_succeeded"):
        await _handle_invoice_paid(db, obj)
    elif event_type == "invoice.payment_failed":
        await _handle_invoice_payment_failed(db, obj)
    elif event_type == "customer.subscription.updated":
        await _handle_subscription_updated(db, obj)
    elif event_type == "customer.subscription.deleted":
        await _handle_subscription_deleted(db, obj)
    elif event_type == "charge.refunded":
        await _handle_charge_refunded(db, obj)
    else:
        logger.info("Ignoring unhandled Stripe event type %s", event_type)


def _object_id(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict):
        candidate = value.get("id")
        if isinstance(candidate, str) and candidate:
            return candidate
    return None


async def _find_subscription_for_object(
    db: AsyncSession, obj: dict[str, Any], metadata: dict[str, Any] | None = None
) -> BillingSubscription | None:
    md = metadata if metadata is not None else (obj.get("metadata") or {})
    if not isinstance(md, dict):
        md = {}
    sub_id = md.get("subscription_id")
    if isinstance(sub_id, str) and sub_id:
        sub = await db.get(BillingSubscription, sub_id)
        if sub is not None:
            return sub
    stripe_sub_id = _object_id(obj.get("subscription"))
    if not stripe_sub_id and obj.get("object") == "subscription":
        stripe_sub_id = _object_id(obj.get("id"))
    if stripe_sub_id:
        sub = await db.scalar(
            select(BillingSubscription).where(
                BillingSubscription.stripe_subscription_id == stripe_sub_id
            )
        )
        if sub is not None:
            return sub
    customer_id = _object_id(obj.get("customer"))
    if customer_id:
        sub = await db.scalar(
            select(BillingSubscription).where(BillingSubscription.stripe_customer_id == customer_id)
        )
        if sub is not None:
            return sub
    workspace_id = md.get("workspace_id")
    if isinstance(workspace_id, str) and workspace_id:
        try:
            return await get_or_create_subscription(db, workspace_id, allow_missing_workspace=True)
        except LookupError:
            return None
    return None


async def _handle_checkout_completed(db: AsyncSession, obj: dict[str, Any]) -> None:
    md = obj.get("metadata") or {}
    if not isinstance(md, dict):
        md = {}
    payment: BillingPayment | None = None
    payment_id = md.get("payment_id")
    if isinstance(payment_id, str) and payment_id:
        payment = await db.get(BillingPayment, payment_id)
    session_id = _object_id(obj.get("id"))
    if payment is None and session_id:
        payment = await db.scalar(
            select(BillingPayment).where(BillingPayment.provider_ref == session_id)
        )
    kind = str(md.get("kind") or (payment.kind if payment else "subscription"))
    if payment is not None and payment.status == "paid":
        return
    workspace_id = md.get("workspace_id") or (payment.workspace_id if payment else None)
    if not isinstance(workspace_id, str) or not workspace_id:
        return

    if kind == "credits":
        sub = await _find_subscription_for_object(db, obj, md)
        if sub is None:
            return
        if payment is None:
            amount = int(obj.get("amount_total") or int(md.get("credits_cost_cents") or 0))
            payment, _ = await _create_paid_payment_and_invoice(
                db,
                workspace_id=workspace_id,
                subscription_id=sub.id,
                user_id=str(md.get("user_id") or "") or None,
                kind="credits",
                amount_cents=amount,
                currency=sub.currency,
                description=f"{int(md.get('credits') or 0)} ORION workflow credits",
                provider="stripe",
                provider_ref=session_id,
                metadata={"credits": int(md.get("credits") or 0)},
            )
        else:
            payment.status = "paid"
            payment.paid_at = datetime.utcnow()
            payment.provider_ref = session_id or payment.provider_ref
            payment.failure_reason = None
            await db.flush()
            if obj.get("invoice"):
                invoice = BillingInvoice(
                    id=str(uuid4()),
                    workspace_id=workspace_id,
                    subscription_id=sub.id,
                    user_id=payment.user_id,
                    number=_invoice_number(datetime.utcnow()),
                    status="paid",
                    amount_cents=int(payment.amount_cents),
                    currency=payment.currency,
                    description=payment.description,
                    line_items_json=[
                        {
                            "description": payment.description,
                            "amount_cents": int(payment.amount_cents),
                        }
                    ],
                    provider_invoice_id=_object_id(obj.get("invoice")),
                    paid_at=datetime.utcnow(),
                )
                db.add(invoice)
                await db.flush()
        credit_count = int(
            md.get("credits") or (payment.metadata_json or {}).get("credits") or 0
        )
        if credit_count > 0:
            # Idempotency guard: only grant once per paid payment.
            ledger_exists = await db.scalar(
                select(BillingUsageEvent.id).where(
                    BillingUsageEvent.event_type == "credits.purchased",
                    BillingUsageEvent.reference_id == payment.id,
                )
            )
            if ledger_exists is None:
                await _grant_credits(
                    db,
                    sub,
                    credit_count=credit_count,
                    user_id=payment.user_id,
                    amount_cents=int(payment.amount_cents),
                    reference_id=payment.id,
                )
        return

    # Subscription checkout
    sub = await _find_subscription_for_object(db, obj, md)
    if sub is None:
        return
    if payment is not None and isinstance(payment.metadata_json, dict):
        stored = payment.metadata_json
        selection = stored.get("selection")
        cycle = stored.get("billing_cycle", md.get("billing_cycle", "monthly"))
        overage_enabled = bool(stored.get("overage_enabled", False))
        spend_cap = stored.get("monthly_spend_cap_cents")
        quote = stored.get("quote")
    else:
        selection = None
        cycle = md.get("billing_cycle", "monthly")
        overage_enabled = str(md.get("overage_enabled", "false")).lower() == "true"
        spend_cap = md.get("monthly_spend_cap_cents")
        quote = None
    if selection is None and md.get("selection_json"):
        try:
            selection = json.loads(str(md["selection_json"]))
        except json.JSONDecodeError:
            selection = None
    catalog = await get_catalog(db)
    if selection:
        try:
            quote = calculate_quote(
                catalog,
                repository_slots=int(selection["repository_slots"]),
                monitoring_frequency=str(selection["monitoring_frequency"]),
                memory_agents=int(selection["memory_agents"]),
                workflow_tier=str(selection["workflow_tier"]),
                execution_infrastructure=str(selection["execution_infrastructure"]),
                team_seats=int(selection["team_seats"]),
                billing_cycle=str(cycle),
                credits_to_purchase=0,
                overage_enabled=overage_enabled,
                monthly_spend_cap_cents=(
                    int(spend_cap) if spend_cap not in (None, "") else None
                ),
            )
        except (CatalogValidationError, KeyError, TypeError, ValueError) as exc:
            raise _error(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "INVALID_PRICING_SELECTION",
                str(exc),
            ) from exc
    if quote is None:
        return
    now = datetime.utcnow()
    _apply_quote_to_subscription(
        sub,
        catalog,
        quote,
        catalog_version=int(catalog.get("version", 1)),
        overage_enabled=bool(quote["payg"]["overage_enabled"]),
    )
    sub.stripe_customer_id = _object_id(obj.get("customer")) or sub.stripe_customer_id
    sub.stripe_subscription_id = _object_id(obj.get("subscription")) or sub.stripe_subscription_id
    await _reset_period(db, sub, start=now)
    amount = (
        int(payment.amount_cents)
        if payment is not None
        else int(quote["recurring_total_cents"])
    )
    if payment is None:
        payment, _ = await _create_paid_payment_and_invoice(
            db,
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=str(md.get("user_id") or "") or None,
            kind="subscription",
            amount_cents=amount,
            currency=quote["currency"],
            description=sub.plan_name,
            provider="stripe",
            provider_ref=session_id,
            metadata={"selection": quote["selection"], "billing_cycle": cycle},
            line_items=quote["line_items"],
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
        )
        invoice = await db.scalar(
            select(BillingInvoice).where(BillingInvoice.subscription_id == sub.id).order_by(
                desc(BillingInvoice.created_at)
            )
        )
    else:
        payment.status = "paid"
        payment.paid_at = now
        payment.provider_ref = session_id or payment.provider_ref
        payment.failure_reason = None
        await db.flush()
        invoice = BillingInvoice(
            id=str(uuid4()),
            workspace_id=workspace_id,
            subscription_id=sub.id,
            user_id=payment.user_id,
            number=_invoice_number(now),
            status="paid",
            amount_cents=amount,
            currency=quote["currency"],
            description=sub.plan_name,
            line_items_json=quote["line_items"],
            provider_invoice_id=_object_id(obj.get("invoice")),
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
            paid_at=now,
        )
        db.add(invoice)
        await db.flush()
    await _add_ledger_event(
        db,
        workspace_id=workspace_id,
        subscription_id=sub.id,
        user_id=payment.user_id if payment else None,
        event_type="subscription.activated",
        amount_cents=amount,
        reference_type="invoice",
        reference_id=invoice.id if invoice else None,
        metadata={"plan_name": sub.plan_name, "billing_cycle": cycle},
    )
    await db.flush()


async def _handle_invoice_paid(db: AsyncSession, obj: dict[str, Any]) -> None:
    sub = await _find_subscription_for_object(db, obj)
    if sub is None:
        return
    catalog = await get_catalog(db)
    now = datetime.utcnow()
    provider_invoice_id = _object_id(obj.get("id"))
    amount = int(obj.get("amount_paid") or obj.get("total") or 0)
    currency = str(obj.get("currency") or sub.currency).upper()
    invoice = None
    if provider_invoice_id:
        invoice = await db.scalar(
            select(BillingInvoice).where(BillingInvoice.provider_invoice_id == provider_invoice_id)
        )
    if invoice is None and provider_invoice_id:
        # Attach a provider invoice id to an invoice created by checkout completion.
        invoice = await db.scalar(
            select(BillingInvoice)
            .where(
                BillingInvoice.subscription_id == sub.id,
                BillingInvoice.provider_invoice_id.is_(None),
                BillingInvoice.status == "paid",
            )
            .order_by(desc(BillingInvoice.created_at))
        )
        if invoice is not None:
            invoice.provider_invoice_id = provider_invoice_id
    period_start = _dt_from_epoch(obj.get("period_start")) or sub.current_period_start
    period_end = _dt_from_epoch(obj.get("period_end")) or sub.current_period_end
    if invoice is None:
        invoice = BillingInvoice(
            id=str(uuid4()),
            workspace_id=sub.workspace_id,
            subscription_id=sub.id,
            user_id=sub.user_id,
            number=_invoice_number(now),
            status="paid",
            amount_cents=amount,
            currency=currency,
            description=f"{sub.plan_name} - subscription renewal",
            line_items_json=[
                {"description": f"{sub.plan_name} ({sub.billing_cycle})", "amount_cents": amount}
            ],
            provider_invoice_id=provider_invoice_id,
            period_start=period_start,
            period_end=period_end,
            paid_at=now,
        )
        db.add(invoice)
    else:
        invoice.status = "paid"
        invoice.paid_at = invoice.paid_at or now
        if amount:
            invoice.amount_cents = amount
    await db.flush()

    payment = None
    if provider_invoice_id:
        payment = await db.scalar(
            select(BillingPayment).where(
                BillingPayment.subscription_id == sub.id,
                BillingPayment.provider_ref == provider_invoice_id,
            )
        )
    if payment is None:
        # Reuse a pending checkout payment or a very recent paid one for the same period.
        payment = await db.scalar(
            select(BillingPayment)
            .where(
                BillingPayment.subscription_id == sub.id,
                BillingPayment.kind == "subscription",
                BillingPayment.status == "pending",
            )
            .order_by(desc(BillingPayment.created_at))
        )
    if payment is None:
        recent_since = sub.current_period_start - timedelta(days=1)
        payment = await db.scalar(
            select(BillingPayment)
            .where(
                BillingPayment.subscription_id == sub.id,
                BillingPayment.kind == "subscription",
                BillingPayment.status == "paid",
                BillingPayment.amount_cents == amount,
                BillingPayment.created_at >= recent_since,
            )
            .order_by(desc(BillingPayment.created_at))
        )
    if payment is None:
        payment = BillingPayment(
            id=str(uuid4()),
            workspace_id=sub.workspace_id,
            subscription_id=sub.id,
            user_id=sub.user_id,
            provider="stripe",
            provider_ref=provider_invoice_id,
            kind="subscription",
            status="paid",
            amount_cents=amount,
            currency=currency,
            description=f"{sub.plan_name} subscription",
            paid_at=now,
        )
        db.add(payment)
    else:
        payment.status = "paid"
        payment.paid_at = payment.paid_at or now
        payment.failure_reason = None
        if provider_invoice_id:
            payment.provider_ref = provider_invoice_id
    await db.flush()

    sub.status = "active"
    sub.payment_status = "paid"
    sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end", sub.cancel_at_period_end))
    sub.stripe_customer_id = _object_id(obj.get("customer")) or sub.stripe_customer_id
    sub.stripe_subscription_id = (
        _object_id(obj.get("subscription")) or sub.stripe_subscription_id
    )
    old_start = sub.current_period_start
    sub.current_period_start = period_start
    sub.current_period_end = period_end
    if period_start != old_start:
        await ensure_usage_period(db, sub, now=period_start)
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=sub.user_id,
        event_type="invoice.paid",
        amount_cents=amount,
        reference_type="invoice",
        reference_id=invoice.id,
        metadata={"provider_invoice_id": provider_invoice_id, "catalog_version": catalog.get("version")},
    )
    await db.flush()


async def _handle_invoice_payment_failed(db: AsyncSession, obj: dict[str, Any]) -> None:
    sub = await _find_subscription_for_object(db, obj)
    if sub is None:
        return
    now = datetime.utcnow()
    provider_invoice_id = _object_id(obj.get("id"))
    amount = int(obj.get("amount_due") or obj.get("total") or 0)
    failure_reason = "Payment failed"
    if isinstance(obj.get("last_finalization_error"), dict):
        failure_reason = str(
            obj["last_finalization_error"].get("message") or failure_reason
        )[:500]
    payment = None
    if provider_invoice_id:
        payment = await db.scalar(
            select(BillingPayment).where(
                BillingPayment.subscription_id == sub.id,
                BillingPayment.provider_ref == provider_invoice_id,
            )
        )
    if payment is None:
        payment = BillingPayment(
            id=str(uuid4()),
            workspace_id=sub.workspace_id,
            subscription_id=sub.id,
            user_id=sub.user_id,
            provider="stripe",
            provider_ref=provider_invoice_id,
            kind="subscription",
            status="failed",
            amount_cents=amount,
            currency=str(obj.get("currency") or sub.currency).upper(),
            description=f"{sub.plan_name} subscription payment",
            failure_reason=failure_reason,
            metadata_json={"provider_invoice_id": provider_invoice_id},
        )
        db.add(payment)
    else:
        payment.status = "failed"
        payment.failure_reason = failure_reason
    invoice = None
    if provider_invoice_id:
        invoice = await db.scalar(
            select(BillingInvoice).where(BillingInvoice.provider_invoice_id == provider_invoice_id)
        )
    if invoice is None:
        invoice = BillingInvoice(
            id=str(uuid4()),
            workspace_id=sub.workspace_id,
            subscription_id=sub.id,
            user_id=sub.user_id,
            number=_invoice_number(now),
            status="open",
            amount_cents=amount,
            currency=str(obj.get("currency") or sub.currency).upper(),
            description=f"{sub.plan_name} subscription payment failed",
            line_items_json=[
                {"description": sub.plan_name, "amount_cents": amount}
            ],
            provider_invoice_id=provider_invoice_id,
            due_at=now,
        )
        db.add(invoice)
    else:
        invoice.status = "open"
    sub.payment_status = "failed"
    if sub.status in ("active", "trialing"):
        sub.status = "past_due"
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=sub.user_id,
        event_type="payment.failed",
        amount_cents=amount,
        reference_type="invoice",
        reference_id=invoice.id,
        metadata={"provider_invoice_id": provider_invoice_id, "reason": failure_reason},
    )
    await db.flush()


async def _handle_subscription_updated(db: AsyncSession, obj: dict[str, Any]) -> None:
    sub = await _find_subscription_for_object(db, obj)
    if sub is None:
        return
    status_map = {
        "active": "active",
        "trialing": "trialing",
        "past_due": "past_due",
        "canceled": "cancelled",
        "unpaid": "past_due",
        "incomplete": "pending_payment",
        "incomplete_expired": "cancelled",
        "paused": "paused",
    }
    raw_status = str(obj.get("status") or "")
    if raw_status in status_map:
        sub.status = status_map[raw_status]
    sub.cancel_at_period_end = bool(obj.get("cancel_at_period_end", sub.cancel_at_period_end))
    sub.stripe_customer_id = _object_id(obj.get("customer")) or sub.stripe_customer_id
    sub.stripe_subscription_id = _object_id(obj.get("id")) or sub.stripe_subscription_id
    new_start = _dt_from_epoch(obj.get("current_period_start"))
    new_end = _dt_from_epoch(obj.get("current_period_end"))
    if new_start:
        sub.current_period_start = new_start
    if new_end:
        sub.current_period_end = new_end
    if new_start or new_end:
        await ensure_usage_period(db, sub)
    if sub.status == "cancelled":
        sub.cancelled_at = sub.cancelled_at or datetime.utcnow()
        free_limit = int((await get_catalog(db))["free_plan"]["included"]["workflow_limit"])
        usage = await ensure_usage_period(db, sub)
        usage.included_limit = free_limit
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=sub.user_id,
        event_type="subscription.updated",
        metadata={"provider_status": raw_status, "cancel_at_period_end": sub.cancel_at_period_end},
    )
    await db.flush()


async def _handle_subscription_deleted(db: AsyncSession, obj: dict[str, Any]) -> None:
    sub = await _find_subscription_for_object(db, obj)
    if sub is None:
        return
    sub.status = "cancelled"
    sub.cancel_at_period_end = False
    sub.cancelled_at = datetime.utcnow()
    sub.payment_status = "cancelled"
    free_limit = int((await get_catalog(db))["free_plan"]["included"]["workflow_limit"])
    usage = await ensure_usage_period(db, sub)
    usage.included_limit = free_limit
    await _add_ledger_event(
        db,
        workspace_id=sub.workspace_id,
        subscription_id=sub.id,
        user_id=sub.user_id,
        event_type="subscription.deleted",
    )
    await db.flush()


async def _handle_charge_refunded(db: AsyncSession, obj: dict[str, Any]) -> None:
    charge_id = _object_id(obj.get("id"))
    payment = None
    if charge_id:
        payment = await db.scalar(
            select(BillingPayment).where(BillingPayment.provider_ref == charge_id)
        )
    if payment is None:
        payment_intent = _object_id(obj.get("payment_intent"))
        if payment_intent:
            payment = await db.scalar(
                select(BillingPayment).where(BillingPayment.provider_ref == payment_intent)
            )
    if payment is None:
        return
    refunded = bool(obj.get("refunded")) or int(obj.get("amount_refunded") or 0) > 0
    if not refunded:
        return
    payment.status = "refunded"
    sub = (
        await db.get(BillingSubscription, payment.subscription_id)
        if payment.subscription_id
        else None
    )
    if sub is not None and payment.kind == "credits":
        credit_count = int((payment.metadata_json or {}).get("credits") or 0)
        if credit_count:
            await _release_credit_refund(
                db,
                sub,
                credit_count=credit_count,
                user_id=payment.user_id,
                reference_id=payment.id,
            )
    if sub is not None and payment.kind == "subscription":
        sub.payment_status = "refunded"
    ledger_sub_id = payment.subscription_id
    if not ledger_sub_id:
        ledger_sub_id = await db.scalar(
            select(BillingSubscription.id).where(
                BillingSubscription.workspace_id == payment.workspace_id
            )
        )
    if ledger_sub_id:
        await _add_ledger_event(
            db,
            workspace_id=payment.workspace_id,
            subscription_id=ledger_sub_id,
            user_id=payment.user_id,
            event_type="payment.refunded",
            amount_cents=int(obj.get("amount_refunded") or payment.amount_cents),
            reference_type="payment",
            reference_id=payment.id,
            metadata={"charge_id": charge_id},
        )
    await db.flush()
