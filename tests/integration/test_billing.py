"""Integration and unit tests for Subscription & Billing, quotas, and payment webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from collections.abc import AsyncGenerator
from copy import deepcopy
from typing import Any

import pytest
import pytest_asyncio
from httpx import AsyncClient
from orion_api.auth.session import sign_token
from orion_api.config import get_settings
from orion_api.db.models import (
    BillingEntitlementSync,
    BillingPayment,
    BillingSubscription,
    BillingUsageEvent,
    BillingUsagePeriod,
    BillingUsageReservation,
    Installation,
    Repository,
    Task,
    User,
    WorkspaceMember,
)
from orion_api.services.billing_catalog import (
    DEFAULT_CATALOG,
    CatalogValidationError,
    calculate_quote,
    validate_catalog,
)
from orion_api.services.billing_service import (
    release_reservation,
    reserve_workflow_quota,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture(autouse=True)
def billing_default_env(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[None, None]:
    """Pins billing configuration to local dev/test checkout with no live Stripe calls."""
    monkeypatch.setenv("STRIPE_SECRET_KEY", "")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "")
    monkeypatch.setenv("PLATFORM_ADMIN_TOKEN", "")
    monkeypatch.setenv("BILLING_ALLOW_LOCAL_CHECKOUT", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def billing_ctx(
    auth_client: AsyncClient, test_session: AsyncSession
) -> dict[str, Any]:
    """Returns the authenticated dev client plus its persisted workspace/user ids."""
    user = await test_session.scalar(select(User).where(User.github_user_id == 12345678))
    assert user is not None
    member = await test_session.scalar(
        select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)
    )
    assert member is not None
    return {
        "client": auth_client,
        "db": test_session,
        "workspace_id": member.workspace_id,
        "user_id": user.id,
    }


def _selection(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "repository_slots": 1,
        "monitoring_frequency": "ondemand",
        "memory_agents": 1,
        "workflow_tier": "starter",
        "execution_infrastructure": "local",
        "team_seats": 1,
        "billing_cycle": "monthly",
        "overage_enabled": False,
        "monthly_spend_cap_cents": 5000,
    }
    base.update(overrides)
    return base


def _premium_selection(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "repository_slots": 3,
        "monitoring_frequency": "hourly",
        "memory_agents": 2,
        "workflow_tier": "growth",
        "execution_infrastructure": "cloud",
        "team_seats": 3,
        "billing_cycle": "monthly",
        "overage_enabled": False,
        "monthly_spend_cap_cents": 5000,
    }
    base.update(overrides)
    return base


def _stripe_signature(body: bytes, secret: str, timestamp: int | None = None) -> str:
    ts = str(int(time.time()) if timestamp is None else timestamp)
    signed = f"{ts}.".encode("utf-8") + body
    digest = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def test_quote_math_monthly_yearly_discount_credits_and_validation() -> None:
    """Pure quote calculation covers allowances, additional charges, annual discount, and BYOK."""
    catalog = validate_catalog(DEFAULT_CATALOG)
    monthly = calculate_quote(
        catalog,
        repository_slots=3,
        monitoring_frequency="hourly",
        memory_agents=2,
        workflow_tier="growth",
        execution_infrastructure="cloud",
        team_seats=3,
        billing_cycle="monthly",
        credits_to_purchase=10,
        overage_enabled=True,
        monthly_spend_cap_cents=4000,
    )
    # 2 extra repos (2400) + hourly (4900) + 1 extra memory agent (700) + growth (5900)
    # + cloud (9900) + 2 extra seats (1800). Desktop/Web/Android platform bundle is $0.
    assert monthly["monthly_subtotal_cents"] == 25600
    assert monthly["platform_access"]["platform_charge_cents"] == 0
    assert monthly["platform_access"]["no_platform_charge"] is True
    assert monthly["platform_access"]["platforms"] == ["desktop", "web", "android"]
    assert monthly["annual_discount_percent"] == 0.0
    assert monthly["discount_cents"] == 0
    assert monthly["effective_monthly_cents"] == 25600
    assert monthly["recurring_total_cents"] == 25600
    assert monthly["payg"]["credits_to_purchase"] == 10
    assert monthly["payg"]["credits_cost_cents"] == 2500
    assert monthly["payg"]["overage_enabled"] is True
    assert monthly["payg"]["monthly_spend_cap_cents"] == 4000
    assert monthly["total_due_today_cents"] == 28100
    assert monthly["included_allowances"] == {
        "repository_slots": 3,
        "monitoring_frequency": "hourly",
        "memory_agents": 2,
        "workflow_limit": 250,
        "workflow_tier": "growth",
        "execution_infrastructure": "cloud",
        "team_seats": 3,
    }
    assert monthly["byok"]["ai_token_costs_billed_separately"] is True
    assert monthly["byok"]["provider_keys_configured_by_user"] is True

    yearly = calculate_quote(
        catalog,
        repository_slots=3,
        monitoring_frequency="hourly",
        memory_agents=2,
        workflow_tier="growth",
        execution_infrastructure="cloud",
        team_seats=3,
        billing_cycle="yearly",
        credits_to_purchase=10,
        overage_enabled=True,
        monthly_spend_cap_cents=4000,
    )
    assert yearly["months"] == 12
    assert yearly["billing_period_subtotal_cents"] == 307200
    assert yearly["annual_discount_percent"] == 20.0
    assert yearly["discount_cents"] == 61440
    assert yearly["recurring_total_cents"] == 245760
    assert yearly["effective_monthly_cents"] == 20480
    assert yearly["total_due_today_cents"] == 248260

    with pytest.raises(CatalogValidationError):
        calculate_quote(
            catalog,
            repository_slots=999,
            monitoring_frequency="hourly",
            memory_agents=1,
            workflow_tier="starter",
            execution_infrastructure="local",
            team_seats=1,
            billing_cycle="monthly",
        )
    with pytest.raises(CatalogValidationError):
        calculate_quote(
            catalog,
            repository_slots=1,
            monitoring_frequency="not-an-option",
            memory_agents=1,
            workflow_tier="starter",
            execution_infrastructure="local",
            team_seats=1,
            billing_cycle="monthly",
        )
    with pytest.raises(CatalogValidationError):
        calculate_quote(
            catalog,
            repository_slots=1,
            monitoring_frequency="ondemand",
            memory_agents=1,
            workflow_tier="starter",
            execution_infrastructure="local",
            team_seats=1,
            billing_cycle="weekly",
        )
    assert "platforms" in validate_catalog(DEFAULT_CATALOG)["platform_access"]


@pytest.mark.asyncio
async def test_billing_api_requires_auth_and_quote_endpoint(client: AsyncClient) -> None:
    """Billing endpoints reject anonymous access; quote endpoint validates workspace and options."""
    unauth = await client.get("/api/v1/billing/overview")
    assert unauth.status_code == 401
    unauth_quote = await client.post("/api/v1/billing/quote", json=_selection())
    assert unauth_quote.status_code == 401


@pytest.mark.asyncio
async def test_billing_quote_endpoint_and_validation(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]

    res = await client.post(
        f"/api/v1/billing/quote?workspace_id={ws_id}",
        json=_premium_selection(billing_cycle="yearly", credits_to_purchase=4),
    )
    assert res.status_code == 200, res.text
    quote = res.json()
    assert quote["monthly_subtotal_cents"] == 25600
    assert quote["recurring_total_cents"] == 245760
    assert quote["payg"]["credits_cost_cents"] == 1000
    assert quote["total_due_today_cents"] == 246760

    bad_option = await client.post(
        f"/api/v1/billing/quote?workspace_id={ws_id}",
        json=_selection(workflow_tier="does-not-exist"),
    )
    assert bad_option.status_code == 422
    assert bad_option.json()["detail"]["code"] == "INVALID_PRICING_SELECTION"

    bad_shape = await client.post(
        f"/api/v1/billing/quote?workspace_id={ws_id}",
        json=_selection(repository_slots=0),
    )
    assert bad_shape.status_code == 422

    # Catalog endpoint exposes DB-backed prices and provider availability, not hardcoded UI prices.
    catalog_res = await client.get("/api/v1/billing/catalog")
    assert catalog_res.status_code == 200
    body = catalog_res.json()
    assert body["stripe_configured"] is False
    assert body["local_checkout_available"] is True
    assert body["catalog"]["resources"]["workflow_tier"]["options"][0]["id"] == "starter"


@pytest.mark.asyncio
async def test_free_plan_overview_entitlements_usage_summary_and_platform_sync(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    db: AsyncSession = billing_ctx["db"]
    ws_id = billing_ctx["workspace_id"]

    overview_res = await client.get(f"/api/v1/billing/overview?workspace_id={ws_id}")
    assert overview_res.status_code == 200, overview_res.text
    overview = overview_res.json()
    assert overview["workspace_id"] == ws_id
    assert overview["subscription"]["status"] == "free"
    assert overview["subscription"]["plan_name"] == "Free"
    assert overview["subscription"]["recurring_price_cents"] == 0
    assert overview["entitlements"]["effective_source"] == "free"
    assert overview["entitlements"]["effective_plan"]["is_paid"] is False
    assert overview["entitlements"]["limits"] == {
        "repository_slots": 5,
        "monitoring_frequency": "daily",
        "memory_agents": 1,
        "workflows_per_month": 100,
        "execution_infrastructure": "local",
        "team_seats": 3,
    }
    assert overview["entitlements"]["platforms"]["desktop"] is True
    assert overview["entitlements"]["platforms"]["web"] is True
    assert overview["entitlements"]["platforms"]["android"] is True
    assert overview["entitlements"]["platforms"]["all_included"] is True
    assert overview["entitlements"]["platforms"]["platform_charge_cents"] == 0
    assert overview["entitlements"]["byok"]["ai_token_costs_billed_separately"] is True
    assert overview["usage"]["included_limit"] == 100
    assert overview["usage"]["credits_balance"] == 0
    assert overview["payment_status"]["subscription_status"] == "free"
    assert overview["payment_status"]["stripe_configured"] is False
    assert overview["payment_status"]["local_checkout_available"] is True

    # Existing measured usage summary now carries real billing plan/status without losing counts.
    usage_res = await client.get(f"/api/v1/usage/summary?workspace_id={ws_id}")
    assert usage_res.status_code == 200, usage_res.text
    usage = usage_res.json()
    assert usage["billing_configured"] is True
    assert usage["plan"] == "Free"
    assert usage["tasks_total"] == 0
    assert usage["runs_total"] == 0
    assert usage["security_scans_total"] == 0
    assert usage["sessions_total"] == 0
    assert usage["messages_total"] == 0
    assert usage["measured_cost_usd"] == 0.0
    assert usage["token_usage_tracked"] is False
    assert usage["byok_ai_costs_separate"] is True
    assert usage["billing"] == {
        "status": "free",
        "payment_status": "not_required",
        "plan_name": "Free",
        "billing_cycle": "monthly",
        "credits_balance": 0,
        "workflow_limit": 100,
        "workflows_used": 0,
        "overage_enabled": False,
        "monthly_spend_cap_cents": 0,
    }

    # Entitlements synchronize across Web, Desktop, and Android and record the client sync.
    sync = await client.post(
        f"/api/v1/billing/entitlements/sync?workspace_id={ws_id}",
        json={"platform": "android", "device_id": "pixel-test-1"},
    )
    assert sync.status_code == 200, sync.text
    synced = sync.json()
    assert synced["synced"]["platform"] == "android"
    assert synced["synced"]["device_id"] == "pixel-test-1"
    assert synced["platforms"]["desktop"] is True

    # Repeat sync updates the same device row rather than duplicating it.
    await client.post(
        f"/api/v1/billing/entitlements/sync?workspace_id={ws_id}",
        json={"platform": "android", "device_id": "pixel-test-1"},
    )
    web_sync = await client.get(
        f"/api/v1/billing/entitlements?workspace_id={ws_id}&platform=web&device_id=web-1"
    )
    assert web_sync.status_code == 200
    assert web_sync.json()["synced"]["platform"] == "web"
    rows = (await db.scalars(select(BillingEntitlementSync))).all()
    assert {(row.platform, row.device_id) for row in rows} == {
        ("android", "pixel-test-1"),
        ("web", "web-1"),
    }

    bad_sync = await client.post(
        f"/api/v1/billing/entitlements/sync?workspace_id={ws_id}",
        json={"platform": "ios"},
    )
    assert bad_sync.status_code == 422


@pytest.mark.asyncio
async def test_usage_summary_without_workspace_is_safe_free_state(
    client: AsyncClient, test_session: AsyncSession
) -> None:
    """Users without a workspace still receive a valid billing-free summary with no crash."""
    user = User(id=str(uuid.uuid4()), github_user_id=777001, display_name="Lonely User")
    test_session.add(user)
    await test_session.commit()
    token = sign_token({"user_id": user.id}, get_settings().session_secret)
    res = await client.get(
        "/api/v1/usage/summary", headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["billing_configured"] is True
    assert body["billing"] is None
    assert body["plan"] is None
    assert body["byok_ai_costs_separate"] is True


@pytest.mark.asyncio
async def test_local_subscription_activation_renewal_quote_and_noop_save(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]

    res = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_premium_selection(overage_enabled=True, monthly_spend_cap_cents=10000),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["checkout_required"] is False
    assert body["checkout_url"] is None
    assert body["payment"]["status"] == "paid"
    assert body["payment"]["amount_cents"] == 25600
    assert body["invoice"]["amount_cents"] == 25600
    assert body["subscription"]["status"] == "active"
    assert body["subscription"]["plan_name"] == "ORION 250 workflows / month - Monthly"
    assert body["subscription"]["recurring_price_cents"] == 25600
    assert body["subscription"]["included_repository_slots"] == 3
    assert body["subscription"]["monitoring_frequency"] == "hourly"
    assert body["subscription"]["included_memory_agents"] == 2
    assert body["subscription"]["included_workflows"] == 250
    assert body["subscription"]["included_team_seats"] == 3
    assert body["subscription"]["execution_infrastructure"] == "cloud"
    assert body["subscription"]["overage_enabled"] is True
    assert body["subscription"]["monthly_spend_cap_cents"] == 10000
    assert body["entitlements"]["effective_source"] == "subscription"
    assert body["entitlements"]["effective_plan"]["is_paid"] is True
    assert body["entitlements"]["limits"]["workflows_per_month"] == 250
    assert body["entitlements"]["limits"]["repository_slots"] == 3
    assert body["entitlements"]["features"]["cloud_execution"] is True
    assert body["quote"]["monthly_subtotal_cents"] == 25600

    # Same configuration is an idempotent no-op save: no duplicate charge, PAYG still updates.
    repeated = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_premium_selection(overage_enabled=True, monthly_spend_cap_cents=12000),
    )
    assert repeated.status_code == 200, repeated.text
    repeated_body = repeated.json()
    assert repeated_body["payment"] is None
    assert repeated_body["checkout_required"] is False
    assert repeated_body["subscription"]["monthly_spend_cap_cents"] == 12000
    assert repeated_body["entitlements"]["payg"]["monthly_spend_cap_cents"] == 12000

    payments_res = await client.get(f"/api/v1/billing/payments?workspace_id={ws_id}")
    assert payments_res.status_code == 200
    assert len(payments_res.json()["payments"]) == 1

    invoices_res = await client.get(f"/api/v1/billing/invoices?workspace_id={ws_id}")
    assert invoices_res.status_code == 200
    invoices = invoices_res.json()["invoices"]
    assert len(invoices) == 1
    assert invoices[0]["status"] == "paid"
    invoice_id = invoices[0]["id"]
    download = await client.get(
        f"/api/v1/billing/invoices/{invoice_id}/download?workspace_id={ws_id}"
    )
    assert download.status_code == 200
    assert invoices[0]["number"] in download.text
    assert "AI provider API usage (BYOK)" in download.text

    # Switching to yearly applies the catalog annual discount to the recurring charge.
    yearly = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_premium_selection(billing_cycle="yearly", monthly_spend_cap_cents=12000),
    )
    assert yearly.status_code == 200, yearly.text
    yearly_body = yearly.json()
    assert yearly_body["subscription"]["billing_cycle"] == "yearly"
    assert yearly_body["subscription"]["recurring_price_cents"] == 245760
    assert yearly_body["subscription"]["effective_monthly_cents"] == 20480
    assert yearly_body["subscription"]["annual_discount_percent"] == 20.0
    assert yearly_body["subscription"]["plan_name"] == (
        "ORION 250 workflows / month - Yearly"
    )
    assert yearly_body["payment"]["amount_cents"] == 245760

    events_res = await client.get(f"/api/v1/billing/usage?workspace_id={ws_id}")
    assert events_res.status_code == 200
    usage_history = events_res.json()
    assert usage_history["workspace_id"] == ws_id
    assert len(usage_history["periods"]) >= 1
    assert usage_history["current"]["included_limit"] == 250


@pytest.mark.asyncio
async def test_payg_controls_and_credit_purchase_idempotency(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]

    payg = await client.patch(
        f"/api/v1/billing/subscription/payg?workspace_id={ws_id}",
        json={"overage_enabled": True, "monthly_spend_cap_cents": 3000},
    )
    assert payg.status_code == 200, payg.text
    payg_body = payg.json()
    assert payg_body["subscription"]["overage_enabled"] is True
    assert payg_body["subscription"]["monthly_spend_cap_cents"] == 3000
    assert payg_body["entitlements"]["payg"]["overage_enabled"] is True
    assert payg_body["entitlements"]["payg"]["overage_remaining_cents"] == 3000

    too_high = await client.patch(
        f"/api/v1/billing/subscription/payg?workspace_id={ws_id}",
        json={"monthly_spend_cap_cents": 999999999},
    )
    assert too_high.status_code == 422
    assert too_high.json()["detail"]["code"] == "INVALID_SPEND_CAP"

    purchase = await client.post(
        f"/api/v1/billing/credits/purchase?workspace_id={ws_id}",
        json={"credits": 10, "idempotency_key": "credit-buy-1"},
    )
    assert purchase.status_code == 200, purchase.text
    purchase_body = purchase.json()
    assert purchase_body["checkout_required"] is False
    assert purchase_body["payment"]["status"] == "paid"
    assert purchase_body["payment"]["amount_cents"] == 2500
    assert purchase_body["credits_cost_cents"] == 2500
    assert purchase_body["credits_balance"] == 10
    assert purchase_body["invoice"]["amount_cents"] == 2500
    assert purchase_body["entitlements"]["usage"]["credits_balance"] == 10
    payment_id = purchase_body["payment"]["id"]

    replay = await client.post(
        f"/api/v1/billing/credits/purchase?workspace_id={ws_id}",
        json={"credits": 10, "idempotency_key": "credit-buy-1"},
    )
    assert replay.status_code == 200, replay.text
    replay_body = replay.json()
    assert replay_body["payment"]["id"] == payment_id
    assert replay_body["credits_balance"] == 10

    second = await client.post(
        f"/api/v1/billing/credits/purchase?workspace_id={ws_id}",
        json={"credits": 4, "idempotency_key": "credit-buy-2"},
    )
    assert second.status_code == 200
    assert second.json()["credits_balance"] == 14

    invalid_qty = await client.post(
        f"/api/v1/billing/credits/purchase?workspace_id={ws_id}",
        json={"credits": 0},
    )
    assert invalid_qty.status_code == 422


@pytest.mark.asyncio
async def test_quota_reservation_order_caps_release_and_idempotency(
    billing_ctx: dict[str, Any],
) -> None:
    db: AsyncSession = billing_ctx["db"]
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]
    user_id = billing_ctx["user_id"]

    sub = await db.scalar(
        select(BillingSubscription).where(BillingSubscription.workspace_id == ws_id)
    )
    # Force lazy-free creation via API overview so period rows exist.
    await client.get(f"/api/v1/billing/overview?workspace_id={ws_id}")
    sub = await db.scalar(
        select(BillingSubscription).where(BillingSubscription.workspace_id == ws_id)
    )
    assert sub is not None

    # 1. Included allowance: reserve 60 of 100 free workflows.
    r1 = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-1",
        units=60,
    )
    assert r1 is not None
    assert (r1.included_units, r1.credit_units, r1.overage_units) == (60, 0, 0)
    await db.commit()

    # 2. Over-limit without credits or overage fails and leaves counters unchanged.
    with pytest.raises(Exception) as exc_info:
        await reserve_workflow_quota(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            reference_type="task",
            reference_id="task-2",
            units=50,
        )
    assert getattr(exc_info.value, "status_code", None) == 402
    assert exc_info.value.detail["code"] == "WORKFLOW_QUOTA_EXCEEDED"

    # 3. Buy 10 credits: next reservation consumes included first, then credits.
    purchase = await client.post(
        f"/api/v1/billing/credits/purchase?workspace_id={ws_id}",
        json={"credits": 10, "idempotency_key": "quota-credits-1"},
    )
    assert purchase.status_code == 200, purchase.text
    r2 = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-3",
        units=50,
    )
    assert r2 is not None
    assert (r2.included_units, r2.credit_units, r2.overage_units) == (40, 10, 0)
    await db.commit()
    await db.refresh(sub)
    assert sub.credits_balance == 0

    period = await db.scalar(
        select(BillingUsagePeriod).where(BillingUsagePeriod.workspace_id == ws_id)
    )
    assert period is not None
    await db.refresh(period)
    assert period.included_used == 100
    assert period.credits_used == 10
    assert period.overage_spend_cents == 0

    # 4. Releasing the reservation restores included usage and refunds credits.
    released = await release_reservation(db, r2.id, reason="task cancelled")
    assert released is not None
    assert released.status == "released"
    await db.commit()
    await db.refresh(period)
    await db.refresh(sub)
    assert period.included_used == 60
    assert period.credits_used == 0
    assert sub.credits_balance == 10

    # 5. Still no overage: a 55-unit reservation cannot fit in 40 included + 10 credits.
    with pytest.raises(Exception) as exc_info:
        await reserve_workflow_quota(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            reference_type="task",
            reference_id="task-4",
            units=55,
        )
    assert exc_info.value.detail["code"] == "WORKFLOW_QUOTA_EXCEEDED"
    await db.refresh(period)
    assert period.included_used == 60

    # 6. Enable overage with a $10 cap (40 credits worth at $2.50/workflow).
    payg = await client.patch(
        f"/api/v1/billing/subscription/payg?workspace_id={ws_id}",
        json={"overage_enabled": True, "monthly_spend_cap_cents": 1000},
    )
    assert payg.status_code == 200, payg.text

    r3 = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-5",
        units=52,
    )
    assert r3 is not None
    assert (r3.included_units, r3.credit_units, r3.overage_units) == (40, 10, 2)
    assert r3.overage_amount_cents == 500
    await db.commit()
    await db.refresh(period)
    await db.refresh(sub)
    assert period.included_used == 100
    assert period.credits_used == 10
    assert period.overage_used == 2
    assert period.overage_spend_cents == 500
    assert sub.credits_balance == 0

    # 7. Spend cap guard: 3 more workflows ($7.50) would exceed the remaining $5.
    with pytest.raises(Exception) as exc_info:
        await reserve_workflow_quota(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            reference_type="task",
            reference_id="task-6",
            units=3,
        )
    assert exc_info.value.detail["code"] == "MONTHLY_SPEND_CAP_REACHED"
    await db.refresh(period)
    assert period.overage_spend_cents == 500

    # Exactly reaching the cap is allowed; any further unit is rejected.
    r4 = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-7",
        units=2,
    )
    assert r4 is not None and r4.overage_amount_cents == 500
    await db.commit()
    await db.refresh(period)
    assert period.overage_spend_cents == 1000
    with pytest.raises(Exception) as exc_info:
        await reserve_workflow_quota(
            db,
            workspace_id=ws_id,
            user_id=user_id,
            reference_type="task",
            reference_id="task-8",
            units=1,
        )
    assert exc_info.value.detail["code"] == "MONTHLY_SPEND_CAP_REACHED"

    # 8. Release the overage reservation; then verify idempotency key replays are not double-counted.
    await release_reservation(db, r3.id, reason="done")
    await db.commit()
    await db.refresh(period)
    assert period.overage_spend_cents == 500
    assert period.overage_used == 2

    first = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-idem",
        idempotency_key="quota-idem-1",
    )
    await db.commit()
    replay = await reserve_workflow_quota(
        db,
        workspace_id=ws_id,
        user_id=user_id,
        reference_type="task",
        reference_id="task-idem-dup",
        idempotency_key="quota-idem-1",
    )
    assert first is not None and replay is not None
    assert replay.id == first.id
    await db.refresh(period)
    assert period.included_used == 61

    # Legacy synthetic workspaces (not present in workspaces table) skip enforcement gracefully.
    missing = await reserve_workflow_quota(
        db,
        workspace_id="synthetic-workspace-not-in-db",
        reference_type="task",
        reference_id="legacy-task",
    )
    assert missing is None


@pytest.mark.asyncio
async def test_cancel_and_resume_subscription_flows(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]

    # Free plan cannot be cancelled.
    free_cancel = await client.post(
        f"/api/v1/billing/subscription/cancel?workspace_id={ws_id}",
        json={"at_period_end": True},
    )
    assert free_cancel.status_code == 400
    assert free_cancel.json()["detail"]["code"] == "NO_ACTIVE_SUBSCRIPTION"

    # Activate paid plan.
    active = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_selection(),
    )
    assert active.status_code == 200, active.text
    assert active.json()["subscription"]["status"] == "active"

    # Schedule cancellation at period end; entitlements remain paid until the period ends.
    scheduled = await client.post(
        f"/api/v1/billing/subscription/cancel?workspace_id={ws_id}",
        json={"at_period_end": True},
    )
    assert scheduled.status_code == 200, scheduled.text
    assert scheduled.json()["subscription"]["cancel_at_period_end"] is True
    assert scheduled.json()["subscription"]["status"] == "active"
    assert scheduled.json()["entitlements"]["effective_source"] == "subscription"
    assert scheduled.json()["entitlements"]["effective_plan"]["is_paid"] is True

    resumed = await client.post(
        f"/api/v1/billing/subscription/resume?workspace_id={ws_id}"
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["subscription"]["cancel_at_period_end"] is False
    assert resumed.json()["subscription"]["status"] == "active"

    # Immediate cancellation drops entitlements to the free fallback.
    cancelled = await client.post(
        f"/api/v1/billing/subscription/cancel?workspace_id={ws_id}",
        json={"at_period_end": False},
    )
    assert cancelled.status_code == 200, cancelled.text
    cancel_body = cancelled.json()
    assert cancel_body["subscription"]["status"] == "cancelled"
    assert cancel_body["subscription"]["payment_status"] == "cancelled"
    assert cancel_body["entitlements"]["effective_source"] == "free_fallback"
    assert cancel_body["entitlements"]["effective_plan"]["is_paid"] is False
    assert cancel_body["entitlements"]["limits"]["workflows_per_month"] == 100

    cannot_resume = await client.post(
        f"/api/v1/billing/subscription/resume?workspace_id={ws_id}"
    )
    assert cannot_resume.status_code == 400
    assert cannot_resume.json()["detail"]["code"] == "SUBSCRIPTION_CANCELLED"

    # Resubscribing restores a paid plan with a fresh billing period.
    resubscribed = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_selection(),
    )
    assert resubscribed.status_code == 200, resubscribed.text
    assert resubscribed.json()["subscription"]["status"] == "active"
    assert resubscribed.json()["entitlements"]["effective_source"] == "subscription"


@pytest.mark.asyncio
async def test_stripe_webhook_signature_idempotency_and_event_handlers(
    billing_ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client: AsyncClient = billing_ctx["client"]
    db: AsyncSession = billing_ctx["db"]
    ws_id = billing_ctx["workspace_id"]
    user_id = billing_ctx["user_id"]

    # Activate a local paid plan first so subscription rows exist.
    active = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_selection(),
    )
    assert active.status_code == 200, active.text
    sub = await db.scalar(
        select(BillingSubscription).where(BillingSubscription.workspace_id == ws_id)
    )
    assert sub is not None
    sub_id = sub.id

    # Without a configured webhook secret, the endpoint refuses safely.
    unavailable = await client.post(
        "/webhooks/stripe",
        content=b"{}",
        headers={"Stripe-Signature": "t=1,v1=deadbeef"},
    )
    assert unavailable.status_code == 503
    assert unavailable.json()["detail"]["code"] == "BILLING_WEBHOOK_UNAVAILABLE"

    secret = "whsec_billing_test"
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    get_settings.cache_clear()

    async def post_event(payload: dict[str, Any], *, signature: str | None = None):
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        headers["Stripe-Signature"] = (
            signature if signature is not None else _stripe_signature(body, secret)
        )
        return await client.post("/webhooks/stripe", content=body, headers=headers)

    # Invalid, missing, expired, and malformed payloads are rejected.
    bad_sig = await post_event({"id": "evt_bad", "type": "ping"}, signature="t=1,v1=bad")
    assert bad_sig.status_code == 401
    assert bad_sig.json()["detail"]["code"] == "INVALID_SIGNATURE"

    missing_sig = await client.post("/webhooks/stripe", content=b"{}")
    assert missing_sig.status_code == 401

    expired_body = json.dumps({"id": "evt_old", "type": "ping"}).encode("utf-8")
    expired_sig = _stripe_signature(expired_body, secret, timestamp=int(time.time()) - 10000)
    expired = await client.post(
        "/webhooks/stripe",
        content=expired_body,
        headers={"Stripe-Signature": expired_sig},
    )
    assert expired.status_code == 401

    malformed_body = b"{not-json"
    malformed = await client.post(
        "/webhooks/stripe",
        content=malformed_body,
        headers={"Stripe-Signature": _stripe_signature(malformed_body, secret)},
    )
    assert malformed.status_code == 400
    assert malformed.json()["detail"]["code"] == "INVALID_PAYLOAD"

    # customer.subscription.updated marks cancellation scheduled and records Stripe ids.
    updated_event = {
        "id": "evt_sub_updated_1",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_stripe_123",
                "object": "subscription",
                "metadata": {"subscription_id": sub_id},
                "status": "active",
                "cancel_at_period_end": True,
                "customer": "cus_123",
            }
        },
    }
    processed = await post_event(updated_event)
    assert processed.status_code == 200, processed.text
    assert processed.json()["duplicate"] is False
    assert processed.json()["status"] == "processed"
    await db.refresh(sub)
    assert sub.cancel_at_period_end is True
    assert sub.stripe_subscription_id == "sub_stripe_123"
    assert sub.stripe_customer_id == "cus_123"

    # Replaying the same event id is idempotent.
    duplicate = await post_event(updated_event)
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True
    assert duplicate.json()["event_id"] == "evt_sub_updated_1"

    # invoice.payment_failed marks the subscription past_due and creates an open invoice/payment.
    failed_event = {
        "id": "evt_invoice_failed_1",
        "type": "invoice.payment_failed",
        "data": {
            "object": {
                "id": "in_failed_1",
                "metadata": {"subscription_id": sub_id},
                "amount_due": 1900,
                "currency": "usd",
                "last_finalization_error": {"message": "Card declined"},
            }
        },
    }
    failed = await post_event(failed_event)
    assert failed.status_code == 200, failed.text
    await db.refresh(sub)
    assert sub.status == "past_due"
    assert sub.payment_status == "failed"

    # invoice.paid on the same invoice settles the payment, marks active, and logs paid.
    paid_event = {
        "id": "evt_invoice_paid_1",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_failed_1",
                "metadata": {"subscription_id": sub_id},
                "amount_paid": 1900,
                "currency": "usd",
                "customer": "cus_123",
                "subscription": "sub_stripe_123",
                "period_start": int(time.time()),
                "period_end": int(time.time()) + 30 * 86400,
            }
        },
    }
    paid = await post_event(paid_event)
    assert paid.status_code == 200, paid.text
    await db.refresh(sub)
    assert sub.status == "active"
    assert sub.payment_status == "paid"
    paid_payment = await db.scalar(
        select(BillingPayment).where(BillingPayment.provider_ref == "in_failed_1")
    )
    assert paid_payment is not None
    assert paid_payment.status == "paid"
    assert paid_payment.failure_reason is None

    # checkout.session.completed for a pending credit purchase grants credits exactly once.
    pending_payment = BillingPayment(
        id=str(uuid.uuid4()),
        workspace_id=ws_id,
        subscription_id=sub_id,
        user_id=user_id,
        provider="stripe",
        provider_ref="cs_credits_1",
        kind="credits",
        status="pending",
        amount_cents=1250,
        currency="USD",
        description="5 ORION workflow credits",
        metadata_json={"credits": 5, "credits_cost_cents": 1250},
    )
    db.add(pending_payment)
    await db.commit()

    checkout_event = {
        "id": "evt_checkout_credits_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_credits_1",
                "object": "checkout.session",
                "metadata": {
                    "kind": "credits",
                    "payment_id": pending_payment.id,
                    "workspace_id": ws_id,
                    "subscription_id": sub_id,
                    "user_id": user_id,
                    "credits": "5",
                    "credits_cost_cents": "1250",
                },
                "amount_total": 1250,
            }
        },
    }
    checkout = await post_event(checkout_event)
    assert checkout.status_code == 200, checkout.text
    await db.refresh(sub)
    await db.refresh(pending_payment)
    assert pending_payment.status == "paid"
    assert sub.credits_balance == 5
    grant_events = (
        await db.scalars(
            select(BillingUsageEvent).where(
                BillingUsageEvent.event_type == "credits.purchased",
                BillingUsageEvent.reference_id == pending_payment.id,
            )
        )
    ).all()
    assert len(grant_events) == 1

    # Duplicate event id does not grant credits twice.
    checkout_dup = await post_event(checkout_event)
    assert checkout_dup.status_code == 200
    assert checkout_dup.json()["duplicate"] is True
    await db.refresh(sub)
    assert sub.credits_balance == 5

    # charge.refunded reverses credits once without allowing a negative balance.
    refund_event = {
        "id": "evt_refund_1",
        "type": "charge.refunded",
        "data": {
            "object": {
                "id": "ch_refund_1",
                "payment_intent": "cs_credits_1",
                "refunded": True,
                "amount_refunded": 1250,
            }
        },
    }
    refund = await post_event(refund_event)
    assert refund.status_code == 200, refund.text
    await db.refresh(sub)
    await db.refresh(pending_payment)
    assert pending_payment.status == "refunded"
    assert sub.credits_balance == 0

    # customer.subscription.deleted cancels access and falls back to free entitlements.
    deleted_event = {
        "id": "evt_sub_deleted_1",
        "type": "customer.subscription.deleted",
        "data": {
            "object": {
                "id": "sub_stripe_123",
                "object": "subscription",
                "metadata": {"subscription_id": sub_id},
                "status": "canceled",
            }
        },
    }
    deleted = await post_event(deleted_event)
    assert deleted.status_code == 200, deleted.text
    await db.refresh(sub)
    assert sub.status == "cancelled"
    assert sub.cancel_at_period_end is False
    assert sub.payment_status == "cancelled"

    overview = await client.get(f"/api/v1/billing/overview?workspace_id={ws_id}")
    assert overview.status_code == 200
    assert overview.json()["entitlements"]["effective_source"] == "free_fallback"

    # Unknown event types are acknowledged and recorded without side effects.
    unknown = await post_event({"id": "evt_unknown_1", "type": "customer.created", "data": {}})
    assert unknown.status_code == 200
    assert unknown.json()["status"] == "processed"


@pytest.mark.asyncio
async def test_catalog_update_changes_prices_without_code_changes_and_validates(
    billing_ctx: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    client: AsyncClient = billing_ctx["client"]
    ws_id = billing_ctx["workspace_id"]

    fetched = await client.get("/api/v1/billing/catalog")
    assert fetched.status_code == 200
    catalog = fetched.json()["catalog"]
    assert catalog["version"] == 1

    modified = deepcopy(catalog)
    modified["annual_discount_percent"] = 33.0
    growth = next(
        option
        for option in modified["resources"]["workflow_tier"]["options"]
        if option["id"] == "growth"
    )
    growth["monthly_price_cents"] = 7777

    updated = await client.put("/api/v1/billing/catalog", json=modified)
    assert updated.status_code == 200, updated.text
    updated_catalog = updated.json()["catalog"]
    assert updated_catalog["version"] == 2
    assert updated_catalog["annual_discount_percent"] == 33.0
    growth_after = next(
        option
        for option in updated_catalog["resources"]["workflow_tier"]["options"]
        if option["id"] == "growth"
    )
    assert growth_after["monthly_price_cents"] == 7777

    # Quote reflects the updated DB catalog immediately.
    quote = await client.post(
        f"/api/v1/billing/quote?workspace_id={ws_id}",
        json=_premium_selection(billing_cycle="yearly"),
    )
    assert quote.status_code == 200, quote.text
    q = quote.json()
    # Same selection as the pure test but with growth 5900 -> 7777 = +1877 monthly.
    assert q["monthly_subtotal_cents"] == 27477
    assert q["annual_discount_percent"] == 33.0
    assert q["billing_period_subtotal_cents"] == 27477 * 12
    assert q["discount_cents"] == round(27477 * 12 * 0.33)

    # Invalid catalogs are rejected without overwriting the stored revision.
    invalid_currency = deepcopy(modified)
    invalid_currency["currency"] = "US"
    bad = await client.put("/api/v1/billing/catalog", json=invalid_currency)
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "INVALID_CATALOG"

    missing_android = deepcopy(modified)
    missing_android["platform_access"]["platforms"] = ["desktop", "web"]
    bad_platform = await client.put("/api/v1/billing/catalog", json=missing_android)
    assert bad_platform.status_code == 422

    # When a platform admin token is configured, catalog edits require it.
    monkeypatch.setenv("PLATFORM_ADMIN_TOKEN", "platform-secret-token")
    get_settings.cache_clear()
    denied = await client.put("/api/v1/billing/catalog", json=modified)
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "PLATFORM_ADMIN_REQUIRED"
    wrong = await client.put(
        "/api/v1/billing/catalog",
        json=modified,
        headers={"X-Platform-Admin-Token": "wrong-token"},
    )
    assert wrong.status_code == 403
    allowed = await client.put(
        "/api/v1/billing/catalog",
        json=modified,
        headers={"X-Platform-Admin-Token": "platform-secret-token"},
    )
    assert allowed.status_code == 200
    assert allowed.json()["catalog"]["version"] == 3


@pytest.mark.asyncio
async def test_repository_slot_limit_and_task_workflow_quota_enforcement(
    billing_ctx: dict[str, Any],
) -> None:
    client: AsyncClient = billing_ctx["client"]
    db: AsyncSession = billing_ctx["db"]
    ws_id = billing_ctx["workspace_id"]

    installation = Installation(
        id=str(uuid.uuid4()),
        workspace_id=ws_id,
        github_installation_id=8811001,
        active=True,
    )
    db.add(installation)
    await db.flush()

    repos: list[Repository] = []
    for index in range(5):
        repo = Repository(
            id=str(uuid.uuid4()),
            workspace_id=ws_id,
            installation_id=installation.id,
            github_repo_id=700000 + index,
            full_name=f"acme/repo-{index}",
            enabled=True,
            enable_monitoring=True,
            enable_diagnosis=True,
            enable_repair=True,
        )
        db.add(repo)
        repos.append(repo)
    sixth = Repository(
        id=str(uuid.uuid4()),
        workspace_id=ws_id,
        installation_id=installation.id,
        github_repo_id=700005,
        full_name="acme/repo-5",
        enabled=False,
        enable_monitoring=True,
        enable_diagnosis=True,
        enable_repair=True,
    )
    db.add(sixth)
    await db.commit()

    # Free plan allows 5 enabled repositories; enabling a 6th requires an upgrade.
    blocked = await client.post(f"/api/v1/repos/{sixth.id}/enable")
    assert blocked.status_code == 402, blocked.text
    assert blocked.json()["detail"]["code"] == "REPOSITORY_SLOT_LIMIT_REACHED"
    await db.refresh(sixth)
    assert sixth.enabled is False

    # Upgrade with 10 repository slots and enable the 6th repository.
    upgraded = await client.post(
        f"/api/v1/billing/subscription?workspace_id={ws_id}",
        json=_selection(repository_slots=10),
    )
    assert upgraded.status_code == 200, upgraded.text
    enabled = await client.post(f"/api/v1/repos/{sixth.id}/enable")
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["enabled"] is True

    # Task creation reserves workflow quota atomically through the API route.
    task_payload = {
        "repo_id": sixth.id,
        "workflow_type": "ISSUE_TO_PR",
        "source": {"kind": "manual", "number": 42},
        "objective": "Fix failing tests",
        "requested_base_sha": "a" * 40,
    }
    first_task = await client.post(
        "/api/v1/tasks",
        json=task_payload,
        headers={"Idempotency-Key": "billing-task-1"},
    )
    assert first_task.status_code == 202, first_task.text
    assert first_task.json()["status"] == "QUEUED"
    reservation = await db.scalar(
        select(BillingUsageReservation).where(
            BillingUsageReservation.reference_id == first_task.json()["task_id"]
        )
    )
    assert reservation is not None
    assert reservation.included_units == 1

    # Exhaust the included allowance with no credits/overage: next task is rejected with 402.
    period = await db.scalar(
        select(BillingUsagePeriod).where(
            BillingUsagePeriod.workspace_id == ws_id,
            BillingUsagePeriod.included_used == 1,
        )
    )
    assert period is not None
    period.included_used = period.included_limit
    await db.commit()

    second_task = await client.post(
        "/api/v1/tasks",
        json=task_payload,
        headers={"Idempotency-Key": "billing-task-2"},
    )
    assert second_task.status_code == 402, second_task.text
    assert second_task.json()["detail"]["code"] == "WORKFLOW_QUOTA_EXCEEDED"
    task_count = await db.scalar(
        select(func.count(Task.id)).where(Task.workspace_id == ws_id)
    )
    assert task_count == 1
