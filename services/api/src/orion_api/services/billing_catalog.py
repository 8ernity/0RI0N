"""Configurable pricing catalog and pure subscription quote calculator.

The catalog is persisted in the database (``billing_catalogs``) and can be updated
through the platform-admin catalog API or seeded with ``BILLING_CATALOG_JSON``.
Frontend code never contains prices; all calculations flow through this module.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from orion_api.config import get_settings
from orion_api.db.models import BillingCatalog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

CATALOG_ID = "default"

# Initial editable catalog. These are configuration defaults, not hardcoded UI prices:
# every value is persisted in the database and can be changed via PUT /api/v1/billing/catalog
# or overridden at seed time with BILLING_CATALOG_JSON.
DEFAULT_CATALOG: dict[str, Any] = {
    "version": 1,
    "currency": "USD",
    "annual_discount_percent": 20.0,
    "platform_access": {
        "label": "Desktop + Web + Android",
        "platforms": ["desktop", "web", "android"],
        "monthly_price_cents": 0,
        "included_in_all_plans": True,
    },
    "resources": {
        "repository_slots": {
            "label": "Repository slots",
            "description": "Connected repositories with autonomous automation enabled.",
            "unit_label": "repository",
            "min": 1,
            "max": 250,
            "included": 1,
            "monthly_unit_price_cents": 1200,
        },
        "monitoring_frequency": {
            "label": "Background monitoring frequency",
            "description": "How often ORION polls connected repositories for security and CI events.",
            "options": [
                {"id": "ondemand", "label": "On demand", "monthly_price_cents": 0},
                {"id": "daily", "label": "Daily", "monthly_price_cents": 0},
                {"id": "every_6h", "label": "Every 6 hours", "monthly_price_cents": 1500},
                {"id": "hourly", "label": "Hourly", "monthly_price_cents": 4900},
            ],
        },
        "memory_agents": {
            "label": "Shared Geniffy memory connections",
            "description": "Agents that can read and write the workspace's shared Geniffy memory space.",
            "unit_label": "agent",
            "min": 1,
            "max": 100,
            "included": 1,
            "monthly_unit_price_cents": 700,
        },
        "workflow_tier": {
            "label": "Monthly autonomous workflows",
            "description": "Included autonomous workflow runs per billing period.",
            "options": [
                {
                    "id": "starter",
                    "label": "50 workflows / month",
                    "included_workflows": 50,
                    "monthly_price_cents": 1900,
                },
                {
                    "id": "growth",
                    "label": "250 workflows / month",
                    "included_workflows": 250,
                    "monthly_price_cents": 5900,
                },
                {
                    "id": "scale",
                    "label": "1,000 workflows / month",
                    "included_workflows": 1000,
                    "monthly_price_cents": 14900,
                },
                {
                    "id": "enterprise",
                    "label": "5,000 workflows / month",
                    "included_workflows": 5000,
                    "monthly_price_cents": 39900,
                },
            ],
        },
        "execution_infrastructure": {
            "label": "Execution infrastructure",
            "description": "Where autonomous workflows execute.",
            "options": [
                {"id": "local", "label": "Local", "monthly_price_cents": 0},
                {"id": "hybrid", "label": "Hybrid", "monthly_price_cents": 4900},
                {"id": "cloud", "label": "Cloud", "monthly_price_cents": 9900},
            ],
        },
        "team_seats": {
            "label": "Team member seats",
            "description": "Members who can collaborate in the workspace.",
            "unit_label": "seat",
            "min": 1,
            "max": 500,
            "included": 1,
            "monthly_unit_price_cents": 900,
        },
    },
    "payg": {
        "workflow_credit_unit_price_cents": 250,
        "min_credits": 1,
        "max_credits": 10000,
        "min_spend_cap_cents": 0,
        "max_spend_cap_cents": 500000,
        "default_spend_cap_cents": 5000,
    },
    "free_plan": {
        "name": "Free",
        "included": {
            "repository_slots": 5,
            "monitoring_frequency": "daily",
            "memory_agents": 1,
            "workflow_limit": 100,
            "execution_infrastructure": "local",
            "team_seats": 3,
        },
        "monthly_spend_cap_cents": 0,
        "overage_enabled": False,
    },
}


class CatalogValidationError(ValueError):
    """Raised when a pricing catalog or quote input is invalid."""


def _require_int(value: Any, name: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CatalogValidationError(f"{name} must be an integer")
    if int(value) != value:
        raise CatalogValidationError(f"{name} must be an integer")
    result = int(value)
    if minimum is not None and result < minimum:
        raise CatalogValidationError(f"{name} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise CatalogValidationError(f"{name} must be <= {maximum}")
    return result


def _require_number(
    value: Any, name: str, *, minimum: float | None = None, maximum: float | None = None
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CatalogValidationError(f"{name} must be a number")
    result = float(value)
    if minimum is not None and result < minimum:
        raise CatalogValidationError(f"{name} must be >= {minimum}")
    if maximum is not None and result > maximum:
        raise CatalogValidationError(f"{name} must be <= {maximum}")
    return result


def _option_index(options: list[dict[str, Any]], name: str) -> dict[str, dict[str, Any]]:
    if not isinstance(options, list) or not options:
        raise CatalogValidationError(f"{name} must define at least one option")
    index: dict[str, dict[str, Any]] = {}
    for option in options:
        if not isinstance(option, dict):
            raise CatalogValidationError(f"{name} options must be objects")
        opt_id = option.get("id")
        if not isinstance(opt_id, str) or not opt_id.strip():
            raise CatalogValidationError(f"{name} option is missing an id")
        if opt_id in index:
            raise CatalogValidationError(f"{name} contains duplicate option id '{opt_id}'")
        if not isinstance(option.get("label"), str) or not option["label"].strip():
            raise CatalogValidationError(f"{name} option '{opt_id}' is missing a label")
        option["monthly_price_cents"] = _require_int(
            option.get("monthly_price_cents"), f"{name}.{opt_id}.monthly_price_cents", minimum=0
        )
        index[opt_id] = option
    return index


def validate_catalog(catalog: Any) -> dict[str, Any]:
    """Validates and normalizes a catalog dict; raises CatalogValidationError on bad input."""
    if not isinstance(catalog, dict):
        raise CatalogValidationError("catalog must be a JSON object")
    result = copy.deepcopy(catalog)

    if not isinstance(result.get("currency"), str) or len(result["currency"].strip()) != 3:
        raise CatalogValidationError("currency must be a 3-letter code")
    result["currency"] = result["currency"].strip().upper()
    result["version"] = _require_int(result.get("version", 1), "version", minimum=1)
    result["annual_discount_percent"] = _require_number(
        result.get("annual_discount_percent", 0), "annual_discount_percent", minimum=0, maximum=100
    )

    platform_access = result.get("platform_access")
    if not isinstance(platform_access, dict):
        raise CatalogValidationError("platform_access is required")
    platforms = platform_access.get("platforms")
    if not isinstance(platforms, list) or not all(
        isinstance(p, str) and p.strip() for p in platforms
    ):
        raise CatalogValidationError("platform_access.platforms must be a list of platform names")
    for required_platform in ("desktop", "web", "android"):
        if required_platform not in platforms:
            raise CatalogValidationError(
                "platform_access.platforms must include desktop, web, and android"
            )
    platform_access["platforms"] = list(dict.fromkeys(platforms))
    platform_access["monthly_price_cents"] = _require_int(
        platform_access.get("monthly_price_cents", 0),
        "platform_access.monthly_price_cents",
        minimum=0,
    )

    resources = result.get("resources")
    if not isinstance(resources, dict):
        raise CatalogValidationError("resources is required")
    expected_resources = (
        "repository_slots",
        "monitoring_frequency",
        "memory_agents",
        "workflow_tier",
        "execution_infrastructure",
        "team_seats",
    )
    for key in expected_resources:
        if key not in resources or not isinstance(resources[key], dict):
            raise CatalogValidationError(f"resources.{key} is required")
        resource = resources[key]
        if not isinstance(resource.get("label"), str) or not resource["label"].strip():
            raise CatalogValidationError(f"resources.{key}.label is required")

    for key in ("repository_slots", "memory_agents", "team_seats"):
        resource = resources[key]
        resource["min"] = _require_int(resource.get("min"), f"resources.{key}.min", minimum=1)
        resource["max"] = _require_int(resource.get("max"), f"resources.{key}.max", minimum=resource["min"])
        resource["included"] = _require_int(
            resource.get("included"),
            f"resources.{key}.included",
            minimum=0,
            maximum=resource["max"],
        )
        resource["monthly_unit_price_cents"] = _require_int(
            resource.get("monthly_unit_price_cents"),
            f"resources.{key}.monthly_unit_price_cents",
            minimum=0,
        )

    monitoring_index = _option_index(
        resources["monitoring_frequency"].get("options"), "monitoring_frequency"
    )
    execution_index = _option_index(
        resources["execution_infrastructure"].get("options"),
        "execution_infrastructure",
    )
    workflow_index = _option_index(resources["workflow_tier"].get("options"), "workflow_tier")
    for opt_id, option in workflow_index.items():
        option["included_workflows"] = _require_int(
            option.get("included_workflows"),
            f"workflow_tier.{opt_id}.included_workflows",
            minimum=1,
        )

    payg = result.get("payg")
    if not isinstance(payg, dict):
        raise CatalogValidationError("payg is required")
    payg["workflow_credit_unit_price_cents"] = _require_int(
        payg.get("workflow_credit_unit_price_cents"),
        "payg.workflow_credit_unit_price_cents",
        minimum=1,
    )
    payg["min_credits"] = _require_int(payg.get("min_credits"), "payg.min_credits", minimum=1)
    payg["max_credits"] = _require_int(
        payg.get("max_credits"), "payg.max_credits", minimum=payg["min_credits"]
    )
    payg["min_spend_cap_cents"] = _require_int(
        payg.get("min_spend_cap_cents"), "payg.min_spend_cap_cents", minimum=0
    )
    payg["max_spend_cap_cents"] = _require_int(
        payg.get("max_spend_cap_cents"),
        "payg.max_spend_cap_cents",
        minimum=payg["min_spend_cap_cents"],
    )
    payg["default_spend_cap_cents"] = _require_int(
        payg.get("default_spend_cap_cents"),
        "payg.default_spend_cap_cents",
        minimum=payg["min_spend_cap_cents"],
        maximum=payg["max_spend_cap_cents"],
    )

    free_plan = result.get("free_plan")
    if not isinstance(free_plan, dict):
        raise CatalogValidationError("free_plan is required")
    if not isinstance(free_plan.get("name"), str) or not free_plan["name"].strip():
        raise CatalogValidationError("free_plan.name is required")
    included = free_plan.get("included")
    if not isinstance(included, dict):
        raise CatalogValidationError("free_plan.included is required")
    included["repository_slots"] = _require_int(
        included.get("repository_slots"), "free_plan.repository_slots", minimum=1
    )
    included["memory_agents"] = _require_int(
        included.get("memory_agents"), "free_plan.memory_agents", minimum=1
    )
    included["workflow_limit"] = _require_int(
        included.get("workflow_limit"), "free_plan.workflow_limit", minimum=1
    )
    included["team_seats"] = _require_int(
        included.get("team_seats"), "free_plan.team_seats", minimum=1
    )
    if included.get("monitoring_frequency") not in monitoring_index:
        raise CatalogValidationError("free_plan.monitoring_frequency must be a catalog option")
    if included.get("execution_infrastructure") not in execution_index:
        raise CatalogValidationError("free_plan.execution_infrastructure must be a catalog option")
    free_plan["monthly_spend_cap_cents"] = _require_int(
        free_plan.get("monthly_spend_cap_cents", 0),
        "free_plan.monthly_spend_cap_cents",
        minimum=payg["min_spend_cap_cents"],
        maximum=payg["max_spend_cap_cents"],
    )
    free_plan["overage_enabled"] = bool(free_plan.get("overage_enabled", False))

    return result


async def get_catalog(db: AsyncSession) -> dict[str, Any]:
    """Returns the active DB-backed catalog, seeding it on first use."""
    row = await db.scalar(select(BillingCatalog).where(BillingCatalog.id == CATALOG_ID))
    if row is None:
        seed_raw = get_settings().billing_catalog_json
        if seed_raw:
            try:
                seed = validate_catalog(json.loads(seed_raw))
            except json.JSONDecodeError as exc:
                raise CatalogValidationError("BILLING_CATALOG_JSON is not valid JSON") from exc
        else:
            seed = validate_catalog(DEFAULT_CATALOG)
        row = BillingCatalog(
            id=CATALOG_ID,
            version=seed["version"],
            currency=seed["currency"],
            config_json=seed,
        )
        db.add(row)
        await db.flush()
    catalog = validate_catalog(row.config_json)
    catalog["version"] = row.version
    catalog["currency"] = row.currency
    return catalog


async def update_catalog(
    db: AsyncSession, catalog_payload: dict[str, Any], *, updated_by: str | None = None
) -> dict[str, Any]:
    """Validates and persists a new catalog revision."""
    row = await db.scalar(select(BillingCatalog).where(BillingCatalog.id == CATALOG_ID))
    if row is None:
        row = BillingCatalog(id=CATALOG_ID, version=1, currency="USD", config_json={})
        db.add(row)
    current = validate_catalog({**DEFAULT_CATALOG, **(row.config_json or {})}) if row.config_json else None
    incoming = copy.deepcopy(catalog_payload)
    # Allow clients to omit version; always bump monotonically from the stored catalog.
    incoming["version"] = (current["version"] if current else 1)
    validated = validate_catalog(incoming)
    row.version = (row.version if row.version else 1) + 1
    validated["version"] = row.version
    row.currency = validated["currency"]
    row.config_json = validated
    row.updated_by = updated_by
    await db.flush()
    return validated


def _option(options: list[dict[str, Any]], option_id: str, name: str) -> dict[str, Any]:
    for option in options:
        if option.get("id") == option_id:
            return option
    raise CatalogValidationError(f"Unknown {name} option '{option_id}'")


def _round_cents(value: float) -> int:
    return int(value + 0.5) if value >= 0 else -int(abs(value) + 0.5)


def calculate_quote(
    catalog: dict[str, Any],
    *,
    repository_slots: int,
    monitoring_frequency: str,
    memory_agents: int,
    workflow_tier: str,
    execution_infrastructure: str,
    team_seats: int,
    billing_cycle: str,
    credits_to_purchase: int = 0,
    overage_enabled: bool = False,
    monthly_spend_cap_cents: int | None = None,
) -> dict[str, Any]:
    """Computes a live subscription quote from the catalog without touching the database."""
    if billing_cycle not in ("monthly", "yearly"):
        raise CatalogValidationError("billing_cycle must be 'monthly' or 'yearly'")

    resources = catalog["resources"]

    repo_res = resources["repository_slots"]
    repository_slots = _require_int(
        repository_slots, "repository_slots", minimum=repo_res["min"], maximum=repo_res["max"]
    )
    memory_res = resources["memory_agents"]
    memory_agents = _require_int(
        memory_agents, "memory_agents", minimum=memory_res["min"], maximum=memory_res["max"]
    )
    seat_res = resources["team_seats"]
    team_seats = _require_int(
        team_seats, "team_seats", minimum=seat_res["min"], maximum=seat_res["max"]
    )

    monitoring_option = _option(
        resources["monitoring_frequency"]["options"], monitoring_frequency, "monitoring_frequency"
    )
    execution_option = _option(
        resources["execution_infrastructure"]["options"],
        execution_infrastructure,
        "execution_infrastructure",
    )
    workflow_option = _option(resources["workflow_tier"]["options"], workflow_tier, "workflow_tier")

    def unit_line(
        line_id: str, resource: dict[str, Any], quantity: int, unit_price_cents: int
    ) -> dict[str, Any]:
        included = int(resource["included"])
        billable = max(0, quantity - included)
        return {
            "id": line_id,
            "label": resource["label"],
            "description": resource.get("description", ""),
            "quantity": quantity,
            "included_quantity": included,
            "billable_quantity": billable,
            "unit_label": resource.get("unit_label", "unit"),
            "unit_price_cents": unit_price_cents,
            "monthly_amount_cents": billable * unit_price_cents,
        }

    def flat_line(line_id: str, label: str, description: str, amount_cents: int) -> dict[str, Any]:
        return {
            "id": line_id,
            "label": label,
            "description": description,
            "quantity": 1,
            "included_quantity": 1,
            "billable_quantity": 0,
            "unit_label": "plan",
            "unit_price_cents": amount_cents,
            "monthly_amount_cents": amount_cents,
        }

    platform_access = catalog["platform_access"]
    platform_line = {
        "id": "platform_access",
        "label": "ORION Desktop + Web + Android",
        "description": "Every paid subscription includes all ORION platforms at no extra platform charge.",
        "quantity": 1,
        "included_quantity": 1,
        "billable_quantity": 0,
        "unit_label": "platform bundle",
        "unit_price_cents": platform_access["monthly_price_cents"],
        "monthly_amount_cents": platform_access["monthly_price_cents"],
    }

    line_items: list[dict[str, Any]] = [
        platform_line,
        unit_line(
            "repository_slots",
            repo_res,
            repository_slots,
            int(repo_res["monthly_unit_price_cents"]),
        ),
        flat_line(
            "monitoring_frequency",
            resources["monitoring_frequency"]["label"],
            resources["monitoring_frequency"].get("description", ""),
            int(monitoring_option["monthly_price_cents"]),
        ),
        unit_line(
            "memory_agents",
            memory_res,
            memory_agents,
            int(memory_res["monthly_unit_price_cents"]),
        ),
        flat_line(
            "workflow_tier",
            resources["workflow_tier"]["label"],
            resources["workflow_tier"].get("description", ""),
            int(workflow_option["monthly_price_cents"]),
        ),
        flat_line(
            "execution_infrastructure",
            resources["execution_infrastructure"]["label"],
            resources["execution_infrastructure"].get("description", ""),
            int(execution_option["monthly_price_cents"]),
        ),
        unit_line(
            "team_seats",
            seat_res,
            team_seats,
            int(seat_res["monthly_unit_price_cents"]),
        ),
    ]
    # Preserve human-readable selected option labels on the corresponding quote lines.
    for line in line_items:
        if line["id"] == "monitoring_frequency":
            line["selected_option"] = monitoring_option["id"]
            line["label"] = f"{resources['monitoring_frequency']['label']} - {monitoring_option['label']}"
        elif line["id"] == "execution_infrastructure":
            line["selected_option"] = execution_option["id"]
            line["label"] = (
                f"{resources['execution_infrastructure']['label']} - {execution_option['label']}"
            )
        elif line["id"] == "workflow_tier":
            line["selected_option"] = workflow_option["id"]
            line["label"] = f"{resources['workflow_tier']['label']} - {workflow_option['label']}"

    monthly_subtotal_cents = sum(int(item["monthly_amount_cents"]) for item in line_items)
    months = 12 if billing_cycle == "yearly" else 1
    period_subtotal_cents = monthly_subtotal_cents * months
    annual_discount_percent = (
        float(catalog["annual_discount_percent"]) if billing_cycle == "yearly" else 0.0
    )
    discount_cents = _round_cents(period_subtotal_cents * annual_discount_percent / 100.0)
    recurring_total_cents = period_subtotal_cents - discount_cents
    effective_monthly_cents = _round_cents(recurring_total_cents / months)

    payg = catalog["payg"]
    credits_to_purchase = _require_int(
        credits_to_purchase, "credits_to_purchase", minimum=0, maximum=payg["max_credits"]
    )
    if 0 < credits_to_purchase < payg["min_credits"]:
        raise CatalogValidationError(
            f"credits_to_purchase must be 0 or at least {payg['min_credits']}"
        )
    credit_unit_price = int(payg["workflow_credit_unit_price_cents"])
    credits_cost_cents = credits_to_purchase * credit_unit_price

    if monthly_spend_cap_cents is None:
        monthly_spend_cap_cents = int(payg["default_spend_cap_cents"])
    monthly_spend_cap_cents = _require_int(
        monthly_spend_cap_cents,
        "monthly_spend_cap_cents",
        minimum=payg["min_spend_cap_cents"],
        maximum=payg["max_spend_cap_cents"],
    )

    included_allowances = {
        "repository_slots": repository_slots,
        "monitoring_frequency": monitoring_option["id"],
        "memory_agents": memory_agents,
        "workflow_limit": int(workflow_option["included_workflows"]),
        "workflow_tier": workflow_option["id"],
        "execution_infrastructure": execution_option["id"],
        "team_seats": team_seats,
    }
    additional_charges = [
        {
            "id": item["id"],
            "label": item["label"],
            "billable_quantity": item["billable_quantity"],
            "unit_label": item["unit_label"],
            "unit_price_cents": item["unit_price_cents"],
            "amount_cents": item["monthly_amount_cents"],
        }
        for item in line_items
        if item["monthly_amount_cents"] > 0
    ]

    return {
        "currency": catalog["currency"],
        "catalog_version": catalog.get("version", 1),
        "billing_cycle": billing_cycle,
        "months": months,
        "selection": {
            "repository_slots": repository_slots,
            "monitoring_frequency": monitoring_option["id"],
            "memory_agents": memory_agents,
            "workflow_tier": workflow_option["id"],
            "execution_infrastructure": execution_option["id"],
            "team_seats": team_seats,
        },
        "line_items": line_items,
        "additional_charges": additional_charges,
        "included_allowances": included_allowances,
        "monthly_subtotal_cents": monthly_subtotal_cents,
        "billing_period_subtotal_cents": period_subtotal_cents,
        "annual_discount_percent": annual_discount_percent,
        "discount_cents": discount_cents,
        "recurring_total_cents": recurring_total_cents,
        "effective_monthly_cents": effective_monthly_cents,
        "payg": {
            "workflow_credit_unit_price_cents": credit_unit_price,
            "credits_to_purchase": credits_to_purchase,
            "credits_cost_cents": credits_cost_cents,
            "overage_enabled": bool(overage_enabled),
            "monthly_spend_cap_cents": monthly_spend_cap_cents,
            "min_credits": int(payg["min_credits"]),
            "max_credits": int(payg["max_credits"]),
            "min_spend_cap_cents": int(payg["min_spend_cap_cents"]),
            "max_spend_cap_cents": int(payg["max_spend_cap_cents"]),
        },
        "platform_access": {
            "platforms": list(platform_access["platforms"]),
            "platform_charge_cents": int(platform_access["monthly_price_cents"]),
            "no_platform_charge": int(platform_access["monthly_price_cents"]) == 0,
        },
        "byok": {
            "required": True,
            "provider_keys_configured_by_user": True,
            "ai_token_costs_billed_separately": True,
            "note": "AI provider API keys are supplied by you and AI token charges are paid directly to your provider; they are never included in ORION subscription totals.",
        },
        "total_due_today_cents": recurring_total_cents + credits_cost_cents,
        "recurring_total_per_period_cents": recurring_total_cents,
        "one_time_credits_cents": credits_cost_cents,
    }
