"""Workspace-scoped Subscription & Billing API endpoints."""

from __future__ import annotations

import hmac
from contextlib import suppress
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from orion_api.auth.dependencies import (
    get_current_user,
    get_user_workspace_ids,
    verify_workspace_access,
)
from orion_api.config import get_settings
from orion_api.db.models import BillingPayment, User
from orion_api.db.session import get_db
from orion_api.services import billing_service
from orion_api.services.billing_catalog import (
    CatalogValidationError,
    get_catalog,
    update_catalog,
)
from orion_contracts.models import UserRole
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/api/v1", tags=["billing"])
webhook_router = APIRouter(tags=["billing-webhooks"])


class PlanSelectionRequest(BaseModel):
    repository_slots: int = Field(ge=1)
    monitoring_frequency: str
    memory_agents: int = Field(ge=1)
    workflow_tier: str
    execution_infrastructure: str
    team_seats: int = Field(ge=1)
    billing_cycle: Literal["monthly", "yearly"] = "monthly"
    credits_to_purchase: int = Field(default=0, ge=0)
    overage_enabled: bool = False
    monthly_spend_cap_cents: int | None = Field(default=None, ge=0)


class PaygUpdateRequest(BaseModel):
    overage_enabled: bool | None = None
    monthly_spend_cap_cents: int | None = Field(default=None, ge=0)


class CreditPurchaseRequest(BaseModel):
    credits: int = Field(ge=1)
    idempotency_key: str | None = Field(default=None, max_length=160)


class CancelSubscriptionRequest(BaseModel):
    at_period_end: bool = True


class EntitlementSyncRequest(BaseModel):
    platform: Literal["desktop", "web", "android"]
    device_id: str | None = Field(default=None, max_length=128)


async def _resolve_workspace(
    workspace_id: str | None,
    current_user: User,
    db: AsyncSession,
    *,
    min_role: UserRole = UserRole.VIEWER,
) -> str:
    if workspace_id:
        await verify_workspace_access(workspace_id, current_user, db, min_role=min_role)
        return workspace_id
    ws_ids = await get_user_workspace_ids(current_user.id, db)
    if not ws_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "NO_WORKSPACE", "message": "No workspace is available for billing."},
        )
    chosen = sorted(ws_ids)[0]
    await verify_workspace_access(chosen, current_user, db, min_role=min_role)
    return chosen


def _require_platform_admin(
    x_platform_admin_token: str | None = Header(None, alias="X-Platform-Admin-Token"),
) -> None:
    settings = get_settings()
    configured = (settings.platform_admin_token or "").strip()
    if configured:
        if not x_platform_admin_token or not hmac.compare_digest(
            x_platform_admin_token, configured
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "code": "PLATFORM_ADMIN_REQUIRED",
                    "message": "A valid platform admin token is required to modify pricing.",
                },
            )
        return
    if settings.app_env not in ("development", "test"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "PLATFORM_ADMIN_REQUIRED",
                "message": "Platform admin token is not configured.",
            },
        )


@router.get("/billing/catalog")
async def get_billing_catalog(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns the active DB-backed pricing catalog and payment provider availability."""
    del current_user
    catalog = await get_catalog(db)
    await db.commit()
    settings = get_settings()
    return {
        "catalog": catalog,
        "stripe_configured": settings.stripe_is_configured(),
        "local_checkout_available": settings.local_billing_enabled(),
    }


@router.put("/billing/catalog")
async def put_billing_catalog(
    payload: dict[str, Any] = Body(...),
    _admin: None = Depends(_require_platform_admin),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Updates the DB-backed pricing catalog without code changes (platform admin only)."""
    try:
        catalog = await update_catalog(db, payload, updated_by=current_user.id)
    except CatalogValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_CATALOG", "message": str(exc)},
        ) from exc
    await db.commit()
    return {"catalog": catalog}


@router.post("/billing/quote")
async def post_billing_quote(
    payload: PlanSelectionRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Live pricing calculator: returns the authoritative server-computed quote."""
    await _resolve_workspace(workspace_id, current_user, db)
    quote = await billing_service.quote_subscription(db, payload.model_dump())
    await db.commit()
    return quote


@router.get("/billing/overview")
async def get_billing_overview(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    overview = await billing_service.get_billing_overview(db, ws_id, current_user.id)
    await db.commit()
    return overview


@router.get("/billing/subscription")
async def get_billing_subscription(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    overview = await billing_service.get_billing_overview(db, ws_id, current_user.id)
    await db.commit()
    return {
        "workspace_id": ws_id,
        "subscription": overview["subscription"],
        "entitlements": overview["entitlements"],
        "usage": overview["usage"],
        "payg": overview["payg"],
        "payment_status": overview["payment_status"],
    }


@router.post("/billing/subscription")
async def post_billing_subscription(
    payload: PlanSelectionRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Creates, upgrades, or downgrades the workspace subscription."""
    ws_id = await _resolve_workspace(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    data = payload.model_dump()
    data["credits_to_purchase"] = 0
    result = await billing_service.subscribe(db, ws_id, current_user.id, data)
    await db.commit()
    return result


@router.patch("/billing/subscription/payg")
async def patch_billing_payg(
    payload: PaygUpdateRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Configures pay-as-you-go overage permission and monthly spending cap."""
    ws_id = await _resolve_workspace(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    result = await billing_service.update_payg(
        db,
        ws_id,
        current_user.id,
        overage_enabled=payload.overage_enabled,
        monthly_spend_cap_cents=payload.monthly_spend_cap_cents,
    )
    await db.commit()
    return result


@router.post("/billing/credits/purchase")
async def post_billing_credits_purchase(
    payload: CreditPurchaseRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Purchases additional pay-as-you-go workflow credits."""
    ws_id = await _resolve_workspace(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    result = await billing_service.purchase_credits(
        db,
        ws_id,
        current_user.id,
        credit_count=payload.credits,
        idempotency_key=payload.idempotency_key,
    )
    await db.commit()
    return result


@router.post("/billing/subscription/cancel")
async def post_billing_cancel(
    payload: CancelSubscriptionRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    result = await billing_service.cancel_subscription(
        db, ws_id, current_user.id, at_period_end=payload.at_period_end
    )
    await db.commit()
    return result


@router.post("/billing/subscription/resume")
async def post_billing_resume(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db, min_role=UserRole.ADMIN)
    result = await billing_service.resume_subscription(db, ws_id, current_user.id)
    await db.commit()
    return result


@router.get("/billing/usage")
async def get_billing_usage(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    result = await billing_service.get_usage_history(db, ws_id, current_user.id)
    await db.commit()
    return result


@router.get("/billing/payments")
async def get_billing_payments(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    await billing_service.get_or_create_subscription(db, ws_id, current_user.id)
    rows = (
        await db.scalars(
            select(BillingPayment)
            .where(BillingPayment.workspace_id == ws_id)
            .order_by(desc(BillingPayment.created_at))
            .limit(100)
        )
    ).all()
    await db.commit()
    return {"payments": [billing_service._serialize_payment(row) for row in rows]}


@router.get("/billing/invoices")
async def get_billing_invoices(
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    invoices = await billing_service.list_invoices(db, ws_id, current_user.id)
    await db.commit()
    return {"invoices": invoices}


@router.get("/billing/invoices/{invoice_id}/download")
async def download_billing_invoice(
    invoice_id: str,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlainTextResponse:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    content = await billing_service.get_invoice_document(db, ws_id, current_user.id, invoice_id)
    await db.commit()
    return PlainTextResponse(
        content,
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="orion-invoice-{invoice_id[:12]}.txt"'
        },
    )


@router.get("/billing/entitlements")
async def get_billing_entitlements(
    workspace_id: str | None = Query(None),
    platform: Literal["desktop", "web", "android"] | None = Query(None),
    device_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Returns synchronized workspace entitlements for Desktop, Web, and Android clients."""
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    entitlements = await billing_service.get_entitlements(
        db,
        ws_id,
        current_user.id,
        platform=platform,
        device_id=device_id,
        record_sync=platform is not None,
    )
    await db.commit()
    return entitlements


@router.post("/billing/entitlements/sync")
async def post_billing_entitlements_sync(
    payload: EntitlementSyncRequest,
    workspace_id: str | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ws_id = await _resolve_workspace(workspace_id, current_user, db)
    entitlements = await billing_service.get_entitlements(
        db,
        ws_id,
        current_user.id,
        platform=payload.platform,
        device_id=payload.device_id,
        record_sync=True,
    )
    await db.commit()
    return entitlements


@webhook_router.post("/webhooks/stripe")
@webhook_router.post("/api/v1/billing/webhooks/stripe")
async def stripe_webhook_endpoint(
    request: Request,
    stripe_signature: str | None = Header(None, alias="Stripe-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Verified, idempotent Stripe webhook receiver."""
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > 1024 * 1024:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail={"code": "PAYLOAD_TOO_LARGE", "message": "Webhook payload exceeds 1MB"},
                )
        except ValueError:
            pass
    raw_body = await request.body()
    if len(raw_body) > 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={"code": "PAYLOAD_TOO_LARGE", "message": "Webhook payload exceeds 1MB"},
        )
    try:
        result = await billing_service.process_stripe_webhook(db, raw_body, stripe_signature)
        await db.commit()
        return result
    except HTTPException as exc:
        if exc.status_code >= 500:
            with suppress(Exception):
                await db.commit()
        else:
            with suppress(Exception):
                await db.rollback()
        raise
