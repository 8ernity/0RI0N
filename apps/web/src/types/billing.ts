/**
 * Subscription & Billing contracts.
 *
 * Prices are never hardcoded in the UI: every monetary value comes from the
 * server-side DB-backed catalog, live quote response, or billing records.
 */

export type BillingCycle = "monthly" | "yearly";
export type BillingPlatform = "desktop" | "web" | "android";

export interface BillingPlatformAccess {
  label: string;
  platforms: string[];
  monthly_price_cents: number;
  included_in_all_plans: boolean;
}

export interface BillingUnitResource {
  label: string;
  description?: string;
  unit_label?: string;
  min: number;
  max: number;
  included: number;
  monthly_unit_price_cents: number;
}

export interface BillingOption {
  id: string;
  label: string;
  monthly_price_cents: number;
  included_workflows?: number;
}

export interface BillingOptionResource {
  label: string;
  description?: string;
  options: BillingOption[];
}

export interface BillingCatalog {
  version: number;
  currency: string;
  annual_discount_percent: number;
  platform_access: BillingPlatformAccess;
  resources: {
    repository_slots: BillingUnitResource;
    monitoring_frequency: BillingOptionResource;
    memory_agents: BillingUnitResource;
    workflow_tier: BillingOptionResource;
    execution_infrastructure: BillingOptionResource;
    team_seats: BillingUnitResource;
  };
  payg: {
    workflow_credit_unit_price_cents: number;
    min_credits: number;
    max_credits: number;
    min_spend_cap_cents: number;
    max_spend_cap_cents: number;
    default_spend_cap_cents: number;
  };
  free_plan: {
    name: string;
    included: {
      repository_slots: number;
      monitoring_frequency: string;
      memory_agents: number;
      workflow_limit: number;
      execution_infrastructure: string;
      team_seats: number;
    };
    monthly_spend_cap_cents: number;
    overage_enabled: boolean;
  };
}

export interface BillingCatalogResponse {
  catalog: BillingCatalog;
  stripe_configured: boolean;
  local_checkout_available: boolean;
}

export interface BillingSelection {
  repository_slots: number;
  monitoring_frequency: string;
  memory_agents: number;
  workflow_tier: string;
  execution_infrastructure: string;
  team_seats: number;
  billing_cycle: BillingCycle;
  credits_to_purchase?: number;
  overage_enabled?: boolean;
  monthly_spend_cap_cents?: number | null;
}

export interface BillingQuoteLine {
  id: string;
  label: string;
  description?: string;
  quantity: number;
  included_quantity: number;
  billable_quantity: number;
  unit_label: string;
  unit_price_cents: number;
  monthly_amount_cents: number;
  selected_option?: string;
}

export interface BillingAdditionalCharge {
  id: string;
  label: string;
  billable_quantity: number;
  unit_label: string;
  unit_price_cents: number;
  amount_cents: number;
}

export interface BillingQuote {
  currency: string;
  catalog_version: number;
  billing_cycle: BillingCycle;
  months: number;
  selection: {
    repository_slots: number;
    monitoring_frequency: string;
    memory_agents: number;
    workflow_tier: string;
    execution_infrastructure: string;
    team_seats: number;
  };
  line_items: BillingQuoteLine[];
  additional_charges: BillingAdditionalCharge[];
  included_allowances: {
    repository_slots: number;
    monitoring_frequency: string;
    memory_agents: number;
    workflow_limit: number;
    workflow_tier: string;
    execution_infrastructure: string;
    team_seats: number;
  };
  monthly_subtotal_cents: number;
  billing_period_subtotal_cents: number;
  annual_discount_percent: number;
  discount_cents: number;
  recurring_total_cents: number;
  effective_monthly_cents: number;
  payg: {
    workflow_credit_unit_price_cents: number;
    credits_to_purchase: number;
    credits_cost_cents: number;
    overage_enabled: boolean;
    monthly_spend_cap_cents: number;
    min_credits: number;
    max_credits: number;
    min_spend_cap_cents: number;
    max_spend_cap_cents: number;
  };
  platform_access: {
    platforms: string[];
    platform_charge_cents: number;
    no_platform_charge: boolean;
  };
  byok: {
    required: boolean;
    provider_keys_configured_by_user: boolean;
    ai_token_costs_billed_separately: boolean;
    note: string;
  };
  total_due_today_cents: number;
  recurring_total_per_period_cents: number;
  one_time_credits_cents: number;
}

export interface BillingUsageSnapshot {
  period_start: string;
  period_end: string;
  included_limit: number;
  included_used: number;
  included_remaining: number;
  credits_used: number;
  overage_used: number;
  overage_spend_cents: number;
  credits_balance: number;
  workflows_used_total: number;
}

export interface BillingPaygSnapshot {
  overage_enabled: boolean;
  monthly_spend_cap_cents: number;
  overage_spent_cents: number;
  overage_remaining_cents: number;
  overage_price_cents: number;
  credit_unit_price_cents: number;
  credits_balance: number;
}

export interface BillingSubscription {
  id: string;
  workspace_id: string;
  plan_name: string;
  status: string;
  billing_cycle: BillingCycle;
  currency: string;
  recurring_price_cents: number;
  effective_monthly_cents: number;
  annual_discount_percent: number;
  selection: Partial<BillingSelection>;
  included_repository_slots: number;
  monitoring_frequency: string;
  included_memory_agents: number;
  included_workflows: number;
  included_team_seats: number;
  execution_infrastructure: string;
  credits_balance: number;
  overage_enabled: boolean;
  monthly_spend_cap_cents: number;
  overage_price_cents: number;
  payment_status: string;
  cancel_at_period_end: boolean;
  current_period_start: string;
  current_period_end: string;
  cancelled_at: string | null;
  period_usage: {
    included_limit: number;
    included_used: number;
    credits_used: number;
    overage_used: number;
    overage_spend_cents: number;
  };
  catalog_version: number;
  has_stripe_subscription: boolean;
}

export interface BillingEntitlements {
  workspace_id: string;
  subscription_id: string;
  version: string;
  effective_source: "subscription" | "free" | "free_fallback";
  effective_plan: {
    name: string;
    status: string;
    billing_cycle: BillingCycle;
    is_paid: boolean;
    recurring_price_cents: number;
    currency: string;
  };
  status: string;
  payment_status: string;
  billing_cycle: BillingCycle;
  currency: string;
  cancel_at_period_end: boolean;
  current_period_start: string;
  current_period_end: string;
  catalog_version: number;
  limits: {
    repository_slots: number;
    monitoring_frequency: string;
    memory_agents: number;
    workflows_per_month: number;
    execution_infrastructure: string;
    team_seats: number;
  };
  usage: BillingUsageSnapshot;
  payg: BillingPaygSnapshot;
  platforms: {
    desktop: boolean;
    web: boolean;
    android: boolean;
    all_included: boolean;
    platform_charge_cents: number;
    note: string;
  };
  byok: {
    required: boolean;
    provider_keys_configured_by_user: boolean;
    ai_token_costs_billed_separately: boolean;
    note: string;
  };
  features: {
    autonomous_workflows: boolean;
    background_monitoring: string;
    shared_memory_agents: number;
    cloud_execution: boolean;
    repository_slots: number;
    team_seats: number;
    overage: boolean;
  };
  synced?: {
    platform: BillingPlatform;
    device_id: string;
    synced_at: string;
  };
}

export interface BillingPaymentRecord {
  id: string;
  workspace_id: string;
  subscription_id: string | null;
  provider: string;
  provider_ref: string | null;
  kind: string;
  status: string;
  amount_cents: number;
  currency: string;
  description: string;
  failure_reason: string | null;
  paid_at: string | null;
  created_at: string;
}

export interface BillingInvoiceRecord {
  id: string;
  workspace_id: string;
  subscription_id: string | null;
  number: string;
  status: string;
  amount_cents: number;
  currency: string;
  description: string;
  line_items: Array<Record<string, unknown>>;
  period_start: string | null;
  period_end: string | null;
  due_at: string | null;
  paid_at: string | null;
  created_at: string;
}

export interface BillingEventRecord {
  id: string;
  event_type: string;
  units: number;
  amount_cents: number;
  reference_type: string | null;
  reference_id: string | null;
  created_at: string;
}

export interface BillingPaymentStatus {
  subscription_status: string;
  payment_status: string;
  latest_payment_status: string | null;
  latest_payment_at: string | null;
  stripe_configured: boolean;
  local_checkout_available: boolean;
}

export interface BillingOverview {
  workspace_id: string;
  catalog: BillingCatalog;
  subscription: BillingSubscription;
  entitlements: BillingEntitlements;
  usage: BillingUsageSnapshot;
  payg: BillingPaygSnapshot;
  events: BillingEventRecord[];
  payments: BillingPaymentRecord[];
  invoices: BillingInvoiceRecord[];
  payment_status: BillingPaymentStatus;
}

export interface BillingCheckoutResult {
  subscription?: BillingSubscription;
  entitlements?: BillingEntitlements;
  checkout_required: boolean;
  checkout_url: string | null;
  payment: BillingPaymentRecord | null;
  invoice?: BillingInvoiceRecord | null;
  quote?: BillingQuote;
}

export interface BillingCreditPurchaseResult {
  payment: BillingPaymentRecord;
  invoice?: BillingInvoiceRecord | null;
  checkout_required: boolean;
  checkout_url: string | null;
  credits: number;
  credits_cost_cents: number;
  credits_balance: number;
  entitlements: BillingEntitlements;
}

export interface BillingUsagePeriodRecord {
  id: string;
  period_start: string;
  period_end: string;
  included_limit: number;
  included_used: number;
  credits_used: number;
  overage_used: number;
  overage_spend_cents: number;
}

export interface BillingUsageResponse {
  workspace_id: string;
  current: BillingUsageSnapshot;
  periods: BillingUsagePeriodRecord[];
}
