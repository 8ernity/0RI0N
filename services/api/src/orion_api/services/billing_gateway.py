"""Payment gateway adapter (Stripe REST API) and secure webhook signature verification.

The adapter uses the Stripe HTTP API directly through ``httpx`` so ORION does not
need a heavyweight SDK dependency. All secret material comes from runtime settings
and is never logged or returned to clients.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import httpx
from orion_api.config import get_settings

logger = logging.getLogger(__name__)


class PaymentGatewayError(Exception):
    """Sanitized payment gateway failure safe to surface to API callers."""

    def __init__(self, message: str, *, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def verify_stripe_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
    *,
    tolerance_seconds: int = 300,
    now_timestamp: int | None = None,
) -> bool:
    """Verifies a ``Stripe-Signature`` header (``t=...,v1=...``) in constant time."""
    if not signature_header or not secret:
        return False
    timestamp: str | None = None
    signatures: list[str] = []
    for part in signature_header.split(","):
        key, sep, value = part.strip().partition("=")
        if not sep:
            continue
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if not timestamp or not signatures:
        return False
    try:
        ts_value = int(timestamp)
    except ValueError:
        return False

    import time

    current = int(time.time()) if now_timestamp is None else int(now_timestamp)
    if tolerance_seconds > 0 and abs(current - ts_value) > tolerance_seconds:
        return False

    signed_payload = timestamp.encode("utf-8") + b"." + raw_body
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, candidate) for candidate in signatures)


def _form_value(prefix: str, value: Any, out: dict[str, Any]) -> None:
    """Flattens nested dicts/lists into Stripe's bracket form encoding."""
    if isinstance(value, dict):
        for key, item in value.items():
            _form_value(f"{prefix}[{key}]", item, out)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _form_value(f"{prefix}[{index}]", item, out)
    elif value is not None:
        out[prefix] = str(value).lower() if isinstance(value, bool) else str(value)


async def _stripe_post(path: str, data: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    if not (settings.stripe_secret_key or "").strip():
        raise PaymentGatewayError("Stripe is not configured", status_code=503)
    form: dict[str, Any] = {}
    for key, value in data.items():
        _form_value(key, value, form)
    url = f"{settings.stripe_api_base_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                url,
                data=form,
                headers={
                    "Authorization": f"Bearer {settings.stripe_secret_key.strip()}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
            )
    except httpx.HTTPError as exc:
        logger.warning("Stripe request failed: %s", type(exc).__name__)
        raise PaymentGatewayError("Payment provider is unreachable") from exc
    if response.status_code >= 400:
        logger.warning("Stripe API returned HTTP %s", response.status_code)
        raise PaymentGatewayError("Payment provider rejected the request", status_code=502)
    try:
        payload = response.json()
    except ValueError as exc:
        raise PaymentGatewayError("Payment provider returned an invalid response") from exc
    if not isinstance(payload, dict):
        raise PaymentGatewayError("Payment provider returned an invalid response")
    return payload


async def create_stripe_checkout_session(
    *,
    amount_cents: int,
    currency: str,
    kind: str,
    description: str,
    quantity: int = 1,
    recurring_interval: str | None = None,
    metadata: dict[str, str] | None = None,
    customer_id: str | None = None,
    customer_email: str | None = None,
    success_url: str,
    cancel_url: str,
) -> dict[str, Any]:
    """Creates a Stripe Checkout Session for a subscription or one-time credit purchase."""
    payload: dict[str, Any] = {
        "mode": "subscription" if recurring_interval else "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "line_items": [
            {
                "quantity": quantity,
                "price_data": {
                    "currency": currency.lower(),
                    "unit_amount": int(amount_cents),
                    "product_data": {"name": description},
                    **(
                        {"recurring": {"interval": recurring_interval}}
                        if recurring_interval
                        else {}
                    ),
                },
            }
        ],
        "metadata": {"kind": kind, **(metadata or {})},
    }
    if customer_id:
        payload["customer"] = customer_id
    elif customer_email:
        payload["customer_email"] = customer_email
    return await _stripe_post("/v1/checkout/sessions", payload)


async def cancel_stripe_subscription(subscription_id: str, *, at_period_end: bool) -> dict[str, Any]:
    if not subscription_id:
        raise PaymentGatewayError("Missing provider subscription reference", status_code=400)
    if at_period_end:
        return await _stripe_post(
            f"/v1/subscriptions/{subscription_id}", {"cancel_at_period_end": True}
        )
    response = await _stripe_post(f"/v1/subscriptions/{subscription_id}/cancel", {})
    return response
