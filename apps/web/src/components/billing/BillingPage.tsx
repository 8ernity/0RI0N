"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  Ban,
  CheckCircle2,
  ChevronDown,
  Clock,
  CreditCard,
  Database,
  Download,
  Gauge,
  KeyRound,
  Loader2,
  Minus,
  Play,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  Sparkles,
  Users,
  Wallet,
} from "lucide-react";
import { PageHeader } from "../layout/PageHeader";
import { useAuth } from "../auth/AuthProvider";
import { api } from "../../lib/api-client";
import type {
  BillingEntitlements,
  BillingInvoiceRecord,
  BillingOverview,
  BillingPlatform,
  BillingQuote,
  BillingSelection,
  BillingUsageResponse,
  BillingUsageSnapshot,
} from "../../types/billing";

const CARD_STYLE = {
  backgroundColor: "var(--orion-surface)",
  borderColor: "var(--orion-border)",
};

const INSET_STYLE = {
  backgroundColor: "var(--orion-bg)",
  borderColor: "var(--orion-border)",
};

type BillingTab = "overview" | "plan" | "usage" | "invoices";

const TABS: Array<{ id: BillingTab; label: string }> = [
  { id: "overview", label: "Overview" },
  { id: "plan", label: "Configure Plan" },
  { id: "usage", label: "Usage & Credits" },
  { id: "invoices", label: "Invoices" },
];

function formatMoney(cents: number, currency: string): string {
  const amount = (Number.isFinite(cents) ? cents : 0) / 100;
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: currency || "USD",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${currency || "USD"} ${amount.toFixed(2)}`;
  }
}

function formatDate(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function formatDateTime(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "-";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatLabel(value: string): string {
  return value
    .replace(/[._-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function clampInt(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, Math.round(value)));
}

function detectPlatform(): BillingPlatform {
  if (typeof window !== "undefined" && "__TAURI_INTERNALS__" in window) {
    return "desktop";
  }
  return "web";
}

function getBillingDeviceId(): string {
  if (typeof window === "undefined") return "web";
  const key = "orion_billing_device_id";
  try {
    const existing = window.localStorage.getItem(key);
    if (existing) return existing;
    const generated =
      typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
        ? crypto.randomUUID()
        : `device-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
    window.localStorage.setItem(key, generated);
    return generated;
  } catch {
    return "web-device";
  }
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `credits-${crypto.randomUUID()}`;
  }
  return `credits-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

function statusTone(status: string): string {
  const normalized = status.toLowerCase();
  if (["active", "paid", "trialing", "succeeded"].includes(normalized)) {
    return "border-[#2F5E3A] bg-[#1E3524] text-[#4CAF74]";
  }
  if (["free", "processing", "reserved"].includes(normalized)) {
    return "border-[#264D73] bg-[#1E2E3D] text-[#58A6FF]";
  }
  if (["past_due", "pending", "pending_payment", "paused", "open"].includes(normalized)) {
    return "border-[#523B28] bg-[#332519] text-[#D4A557]";
  }
  if (["cancelled", "failed", "refunded", "unpaid"].includes(normalized)) {
    return "border-[#5E2B2B] bg-[#2D1B1B] text-[#D96B6B]";
  }
  return "border-[var(--orion-border)] bg-[var(--orion-input)] text-[var(--orion-text-secondary)]";
}

function buildSelection(overview: BillingOverview): BillingSelection {
  const { catalog, subscription } = overview;
  const saved = subscription.selection || {};
  const resources = catalog.resources;
  const free = catalog.free_plan.included;

  const pickOption = (
    options: Array<{ id: string }>,
    savedId: unknown,
    fallbackId: string
  ): string => {
    const ids = options.map((option) => option.id);
    if (typeof savedId === "string" && ids.includes(savedId)) return savedId;
    if (ids.includes(fallbackId)) return fallbackId;
    return ids[0] || "";
  };

  const pickInt = (value: unknown, fallback: number, min: number, max: number): number => {
    const numeric = typeof value === "number" && Number.isFinite(value) ? value : fallback;
    return clampInt(numeric, min, max);
  };

  return {
    repository_slots: pickInt(
      saved.repository_slots,
      free.repository_slots,
      resources.repository_slots.min,
      resources.repository_slots.max
    ),
    monitoring_frequency: pickOption(
      resources.monitoring_frequency.options,
      saved.monitoring_frequency,
      free.monitoring_frequency
    ),
    memory_agents: pickInt(
      saved.memory_agents,
      free.memory_agents,
      resources.memory_agents.min,
      resources.memory_agents.max
    ),
    workflow_tier: pickOption(resources.workflow_tier.options, saved.workflow_tier, ""),
    execution_infrastructure: pickOption(
      resources.execution_infrastructure.options,
      saved.execution_infrastructure,
      free.execution_infrastructure
    ),
    team_seats: pickInt(saved.team_seats, free.team_seats, resources.team_seats.min, resources.team_seats.max),
    billing_cycle: subscription.billing_cycle === "yearly" ? "yearly" : "monthly",
  };
}

function StatusPill({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-medium leading-none ${statusTone(status)}`}
    >
      {formatLabel(status)}
    </span>
  );
}

function Panel({
  title,
  description,
  action,
  children,
  className = "",
  bodyClassName = "",
}: {
  title?: string;
  description?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  return (
    <section className={`overflow-hidden rounded-lg border ${className}`} style={CARD_STYLE}>
      {(title || action) && (
        <div
          className="flex flex-wrap items-start justify-between gap-2 border-b px-3.5 py-3"
          style={{ borderColor: "var(--orion-border)" }}
        >
          <div className="min-w-0">
            {title && (
              <h2 className="text-[12px] font-semibold leading-tight" style={{ color: "var(--orion-text)" }}>
                {title}
              </h2>
            )}
            {description && (
              <p className="mt-0.5 text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                {description}
              </p>
            )}
          </div>
          {action}
        </div>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}

function ProgressBar({
  value,
  max,
  tone = "accent",
}: {
  value: number;
  max: number;
  tone?: "accent" | "amber" | "blue";
}) {
  const pct = max > 0 ? Math.min(100, Math.round((value / max) * 100)) : 0;
  const background =
    tone === "amber" ? "#D4A557" : tone === "blue" ? "#58A6FF" : "var(--orion-accent)";
  return (
    <div className="h-1 w-full overflow-hidden rounded-full" style={{ backgroundColor: "var(--orion-input)" }}>
      <div
        className="h-full rounded-full transition-all duration-300"
        style={{ width: `${pct}%`, backgroundColor: background }}
      />
    </div>
  );
}

function StatTile({
  label,
  value,
  hint,
  progress,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  progress?: { value: number; max: number; tone?: "accent" | "amber" | "blue" };
  tone?: "warning" | "danger";
}) {
  return (
    <div className="rounded-lg border p-3" style={CARD_STYLE}>
      <div className="text-[10.5px] font-medium uppercase tracking-wider" style={{ color: "var(--orion-text-secondary)" }}>
        {label}
      </div>
      <div className="mt-1.5 flex flex-wrap items-baseline gap-x-1.5 gap-y-0.5">
        <span
          className="font-mono text-[15px] font-semibold leading-none"
          style={{ color: tone === "danger" ? "#D96B6B" : tone === "warning" ? "#D4A557" : "var(--orion-text)" }}
        >
          {value}
        </span>
        {hint && (
          <span className="text-[10.5px] leading-none" style={{ color: "var(--orion-text-secondary)" }}>
            {hint}
          </span>
        )}
      </div>
      {progress && (
        <div className="mt-2">
          <ProgressBar value={progress.value} max={progress.max} tone={progress.tone} />
        </div>
      )}
    </div>
  );
}

function Stepper({
  value,
  min,
  max,
  onChange,
  busy,
  ariaLabel,
}: {
  value: number;
  min: number;
  max: number;
  onChange: (next: number) => void;
  busy: boolean;
  ariaLabel: string;
}) {
  return (
    <div
      className="flex items-center overflow-hidden rounded-md border"
      style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
    >
      <button
        type="button"
        aria-label={`Decrease ${ariaLabel}`}
        disabled={busy || value <= min}
        onClick={() => onChange(clampInt(value - 1, min, max))}
        className="flex h-7 w-7 items-center justify-center transition hover:bg-[var(--orion-surface-hover)] disabled:cursor-not-allowed disabled:opacity-40"
        style={{ color: "var(--orion-text)" }}
      >
        <Minus className="h-3 w-3" />
      </button>
      <input
        type="number"
        aria-label={ariaLabel}
        min={min}
        max={max}
        value={value}
        disabled={busy}
        onChange={(event) => {
          const next = Number(event.target.value);
          if (Number.isFinite(next)) onChange(clampInt(next, min, max));
        }}
        className="h-7 w-12 border-x bg-transparent text-center font-mono text-[11px] outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
        style={{ borderColor: "var(--orion-border)", color: "var(--orion-text)" }}
      />
      <button
        type="button"
        aria-label={`Increase ${ariaLabel}`}
        disabled={busy || value >= max}
        onClick={() => onChange(clampInt(value + 1, min, max))}
        className="flex h-7 w-7 items-center justify-center transition hover:bg-[var(--orion-surface-hover)] disabled:cursor-not-allowed disabled:opacity-40"
        style={{ color: "var(--orion-text)" }}
      >
        <Plus className="h-3 w-3" />
      </button>
    </div>
  );
}

function SegmentedControl({
  options,
  value,
  onChange,
  busy,
  ariaLabel,
  columns = 1,
}: {
  options: Array<{ id: string; label: string; price_cents: number }>;
  value: string;
  onChange: (next: string) => void;
  busy: boolean;
  ariaLabel: string;
  columns?: 1 | 2;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={ariaLabel}
      className={`grid gap-1 rounded-md border p-1 ${columns === 2 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1"}`}
      style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
    >
      {options.map((option) => {
        const selected = option.id === value;
        return (
          <button
            key={option.id}
            type="button"
            role="radio"
            aria-checked={selected}
            disabled={busy}
            onClick={() => onChange(option.id)}
            className={`flex items-center justify-between gap-2 rounded px-2.5 py-1.5 text-left text-[11.5px] transition disabled:cursor-not-allowed disabled:opacity-50 ${
              selected ? "" : "hover:bg-[var(--orion-surface-hover)]"
            }`}
            style={{
              backgroundColor: selected ? "var(--orion-surface-selected)" : "transparent",
              color: selected ? "var(--orion-text)" : "var(--orion-text-secondary)",
            }}
          >
            <span className="flex min-w-0 items-center gap-1.5">
              {selected && <CheckCircle2 className="h-3 w-3 shrink-0" style={{ color: "var(--orion-accent)" }} />}
              <span className="truncate">{option.label}</span>
            </span>
            <span className="shrink-0 font-mono text-[10.5px]">
              {option.price_cents > 0 ? `${formatMoney(option.price_cents, "USD").replace("USD", "").trim()}/mo` : "Included"}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function ResourceRow({
  icon,
  title,
  summary,
  price,
  expanded,
  onToggle,
  busy,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  summary: string;
  price: string;
  expanded: boolean;
  onToggle: () => void;
  busy: boolean;
  children: React.ReactNode;
}) {
  return (
    <div>
      <button
        type="button"
        aria-expanded={expanded}
        disabled={busy}
        onClick={onToggle}
        className="flex w-full items-center gap-2.5 px-3.5 py-2.5 text-left transition-colors hover:bg-[var(--orion-surface-hover)] disabled:cursor-not-allowed disabled:opacity-60"
        style={{ color: "var(--orion-text)" }}
      >
        <span
          className="grid h-7 w-7 shrink-0 place-items-center rounded-md border"
          style={{
            borderColor: "var(--orion-border)",
            backgroundColor: "var(--orion-input)",
            color: "var(--orion-text-secondary)",
          }}
        >
          {icon}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[12px] font-medium leading-tight">{title}</span>
          <span className="mt-0.5 block truncate text-[11px] leading-tight" style={{ color: "var(--orion-text-secondary)" }}>
            {summary}
          </span>
        </span>
        <span className="shrink-0 font-mono text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
          {price}
        </span>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 transition-transform duration-200 ${expanded ? "rotate-180" : ""}`}
          style={{ color: "var(--orion-text-secondary)" }}
        />
      </button>
      {expanded && (
        <div
          className="orion-reveal border-t px-3.5 py-3"
          style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
        >
          {children}
        </div>
      )}
    </div>
  );
}

function BillingSkeleton() {
  return (
    <div className="space-y-3">
      <div className="h-24 animate-pulse rounded-lg border" style={CARD_STYLE} />
      <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
        {[0, 1, 2, 3].map((item) => (
          <div key={item} className="h-20 animate-pulse rounded-lg border" style={CARD_STYLE} />
        ))}
      </div>
      <div className="h-40 animate-pulse rounded-lg border" style={CARD_STYLE} />
    </div>
  );
}

export function BillingPage() {
  const searchParams = useSearchParams();
  const checkoutResult = searchParams.get("checkout");
  const { user } = useAuth();

  const [overview, setOverview] = useState<BillingOverview | null>(null);
  const [entitlements, setEntitlements] = useState<BillingEntitlements | null>(null);
  const [usageHistory, setUsageHistory] = useState<BillingUsageResponse | null>(null);
  const [selection, setSelection] = useState<BillingSelection | null>(null);
  const [billingCycle, setBillingCycle] = useState<"monthly" | "yearly">("monthly");
  const [overageEnabled, setOverageEnabled] = useState(false);
  const [spendCapCents, setSpendCapCents] = useState(0);
  const [creditsToPurchase, setCreditsToPurchase] = useState(0);
  const [creditsIdempotencyKey, setCreditsIdempotencyKey] = useState(() => newIdempotencyKey());
  const [quote, setQuote] = useState<BillingQuote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<BillingTab>("overview");
  const [expandedResource, setExpandedResource] = useState<string | null>("repository_slots");
  const [notice, setNotice] = useState<string | null>(() => {
    if (checkoutResult === "success") {
      return "Checkout completed. Payment confirmation will appear here once the verified payment webhook is processed.";
    }
    if (checkoutResult === "cancelled") {
      return "Checkout was cancelled. No changes were made to your subscription.";
    }
    return null;
  });

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const nextOverview = await api.getBillingOverview();
      const platform = detectPlatform();
      const deviceId = getBillingDeviceId();
      const [nextEntitlements, nextUsage] = await Promise.all([
        api
          .syncBillingEntitlements(
            { platform, device_id: deviceId },
            nextOverview.workspace_id
          )
          .catch(() => null),
        api.getBillingUsage(nextOverview.workspace_id).catch(() => null),
      ]);
      setOverview(nextOverview);
      setEntitlements(nextEntitlements ?? nextOverview.entitlements);
      setUsageHistory(nextUsage);
      setSelection(buildSelection(nextOverview));
      setBillingCycle(
        nextOverview.subscription.status !== "free" &&
          nextOverview.subscription.billing_cycle === "yearly"
          ? "yearly"
          : "monthly"
      );
      setOverageEnabled(nextOverview.subscription.overage_enabled);
      setSpendCapCents(nextOverview.subscription.monthly_spend_cap_cents);
      setCreditsToPurchase(0);
      setCreditsIdempotencyKey(newIdempotencyKey());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Subscription & Billing.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const workspaceId = overview?.workspace_id;
  const workspaceRole = user?.workspaces
    .find((membership) => membership.workspace_id === workspaceId)
    ?.role.toLowerCase();
  const canManage = !workspaceRole || workspaceRole === "admin" || workspaceRole === "owner";
  const requireAdmin = () => {
    if (canManage) return true;
    setError("Only workspace admins can change subscription, credits, and pay-as-you-go settings.");
    return false;
  };
  const catalog = overview?.catalog;
  const subscription = overview?.subscription;
  const effectiveEntitlements = entitlements ?? overview?.entitlements ?? null;
  const effectiveUsage = effectiveEntitlements?.usage ?? overview?.usage;

  const minSpendCap = catalog?.payg.min_spend_cap_cents ?? 0;
  const maxSpendCap = catalog?.payg.max_spend_cap_cents ?? 0;
  const normalizedSpendCap = clampInt(spendCapCents, minSpendCap, maxSpendCap);

  useEffect(() => {
    if (!selection || !workspaceId) return;
    if (activeTab !== "plan") return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      setQuoteLoading(true);
      setQuoteError(null);
      api
        .quoteBilling(
          {
            ...selection,
            billing_cycle: billingCycle,
            credits_to_purchase: 0,
            overage_enabled: overageEnabled,
            monthly_spend_cap_cents: normalizedSpendCap,
          },
          workspaceId
        )
        .then((nextQuote) => {
          if (!cancelled) setQuote(nextQuote);
        })
        .catch((err) => {
          if (!cancelled) {
            setQuoteError(err instanceof Error ? err.message : "Failed to calculate live quote.");
          }
        })
        .finally(() => {
          if (!cancelled) setQuoteLoading(false);
        });
    }, 180);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [selection, billingCycle, overageEnabled, normalizedSpendCap, workspaceId, activeTab]);

  const updateSelection = (patch: Partial<BillingSelection>) => {
    setSelection((prev) => (prev ? { ...prev, ...patch } : prev));
  };

  const toggleResource = (id: string) => {
    setExpandedResource((prev) => (prev === id ? null : id));
  };

  const handleSubscribe = async () => {
    if (!requireAdmin()) return;
    if (!selection || !workspaceId) return;
    setBusy("subscribe");
    setError(null);
    setNotice(null);
    try {
      const result = await api.subscribeBilling(
        {
          ...selection,
          billing_cycle: billingCycle,
          credits_to_purchase: 0,
          overage_enabled: overageEnabled,
          monthly_spend_cap_cents: normalizedSpendCap,
        },
        workspaceId
      );
      if (result.checkout_required && result.checkout_url) {
        window.location.href = result.checkout_url;
        return;
      }
      setNotice(
        result.subscription?.payment_status === "pending"
          ? "Checkout created. Complete payment to activate this plan."
          : "Subscription updated and entitlements synchronized across platforms."
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update subscription.");
    } finally {
      setBusy(null);
    }
  };

  const handleCancelSubscription = async (atPeriodEnd: boolean) => {
    if (!requireAdmin()) return;
    if (!workspaceId) return;
    if (typeof window !== "undefined") {
      const prompt = atPeriodEnd
        ? "Cancel this subscription at the end of the current billing period?"
        : "Cancel immediately and downgrade this workspace to Free limits?";
      if (!window.confirm(prompt)) return;
    }
    setBusy(atPeriodEnd ? "cancel-end" : "cancel-now");
    setError(null);
    setNotice(null);
    try {
      await api.cancelBillingSubscription(atPeriodEnd, workspaceId);
      setNotice(
        atPeriodEnd
          ? "Cancellation scheduled for the end of the current billing period."
          : "Subscription cancelled. Workspace access falls back to Free limits."
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to cancel subscription.");
    } finally {
      setBusy(null);
    }
  };

  const handleResumeSubscription = async () => {
    if (!requireAdmin()) return;
    if (!workspaceId) return;
    setBusy("resume");
    setError(null);
    setNotice(null);
    try {
      await api.resumeBillingSubscription(workspaceId);
      setNotice("Subscription resumed and will renew automatically.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to resume subscription.");
    } finally {
      setBusy(null);
    }
  };

  const handleSavePayg = async () => {
    if (!requireAdmin()) return;
    if (!workspaceId) return;
    setBusy("payg");
    setError(null);
    setNotice(null);
    try {
      await api.updateBillingPayg(
        {
          overage_enabled: overageEnabled,
          monthly_spend_cap_cents: normalizedSpendCap,
        },
        workspaceId
      );
      setNotice(
        "Pay-as-you-go spending controls saved. Workflows cannot exceed the authorized monthly cap."
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save spending controls.");
    } finally {
      setBusy(null);
    }
  };

  const handleBuyCredits = async () => {
    if (!requireAdmin()) return;
    if (!workspaceId || !catalog) return;
    const minCredits = catalog.payg.min_credits;
    const maxCredits = catalog.payg.max_credits;
    if (creditsToPurchase < minCredits || creditsToPurchase > maxCredits) return;
    setBusy("credits");
    setError(null);
    setNotice(null);
    try {
      const result = await api.purchaseBillingCredits(
        { credits: creditsToPurchase, idempotency_key: creditsIdempotencyKey },
        workspaceId
      );
      if (result.checkout_required && result.checkout_url) {
        window.location.href = result.checkout_url;
        return;
      }
      setNotice(
        `${result.credits.toLocaleString()} workflow credits added. New balance: ${result.credits_balance.toLocaleString()}.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to purchase workflow credits.");
    } finally {
      setBusy(null);
    }
  };

  const handleDownloadInvoice = async (invoice: BillingInvoiceRecord) => {
    if (!workspaceId) return;
    setError(null);
    try {
      const content = await api.downloadBillingInvoice(invoice.id, workspaceId);
      const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `orion-invoice-${invoice.number}.txt`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to download invoice.");
    }
  };

  const currency = overview?.catalog.currency || "USD";

  const renderContent = () => {
    if (loading && !overview) {
      return <BillingSkeleton />;
    }
    if (!overview || !catalog || !subscription || !selection || !effectiveEntitlements || !effectiveUsage) {
      return (
        <div className="rounded-lg border p-6 text-center" style={CARD_STYLE}>
          <AlertTriangle className="mx-auto mb-2 h-5 w-5 text-[#D4A557]" />
          <p className="text-sm" style={{ color: "var(--orion-text)" }}>
            {error || "Subscription & Billing data is unavailable right now."}
          </p>
          <button
            type="button"
            onClick={() => void load()}
            className="mt-4 rounded-md border px-3 py-1.5 text-xs font-medium transition hover:opacity-90"
            style={{
              borderColor: "var(--orion-border)",
              backgroundColor: "var(--orion-input)",
              color: "var(--orion-text)",
            }}
          >
            Retry
          </button>
        </div>
      );
    }

    const resources = catalog.resources;
    const payg = catalog.payg;
    const isPaidEffective = effectiveEntitlements.effective_source === "subscription";
    const activePaidStatus = ["active", "trialing", "past_due"].includes(subscription.status);
    const canCancelAtPeriodEnd = activePaidStatus && !subscription.cancel_at_period_end;
    const canResume = subscription.cancel_at_period_end && subscription.status !== "cancelled";
    const canCancelImmediately = activePaidStatus;

    const usage: BillingUsageSnapshot = effectiveUsage;
    const includedPct =
      usage.included_limit > 0
        ? Math.min(100, Math.round((usage.included_used / usage.included_limit) * 100))
        : 0;
    const spendCap = effectiveEntitlements.payg.monthly_spend_cap_cents;
    const paygSpentPct =
      spendCap > 0
        ? Math.min(100, Math.round((effectiveEntitlements.payg.overage_spent_cents / spendCap) * 100))
        : 0;

    const creditsValid =
      creditsToPurchase >= payg.min_credits && creditsToPurchase <= payg.max_credits;
    const creditsCostCents = creditsToPurchase * payg.workflow_credit_unit_price_cents;

    const platformSynced = effectiveEntitlements.synced;
    const platformLabel = platformSynced?.platform
      ? platformSynced.platform.charAt(0).toUpperCase() + platformSynced.platform.slice(1)
      : detectPlatform() === "desktop"
      ? "Desktop"
      : "Web";

    const ctaLabel = isPaidEffective ? "Update subscription" : "Activate subscription";
    const controlsDisabled = busy !== null || !canManage;

    const optionLabel = (options: Array<{ id: string; label: string }>, id: string) =>
      options.find((option) => option.id === id)?.label || formatLabel(id);

    const quoteLine = (id: string) => quote?.line_items.find((line) => line.id === id);
    const linePrice = (id: string): string => {
      const line = quoteLine(id);
      if (!line) return "-";
      return line.monthly_amount_cents > 0
        ? `${formatMoney(line.monthly_amount_cents, currency)}/mo`
        : "Included";
    };

    const renewalLabel = !isPaidEffective
      ? "No renewal on the free plan"
      : subscription.cancel_at_period_end
      ? `Access ends ${formatDate(subscription.current_period_end)}`
      : `Renews ${formatDate(subscription.current_period_end)}`;

    const totalPaidCents = overview.invoices
      .filter((invoice) => invoice.status.toLowerCase() === "paid")
      .reduce((total, invoice) => total + invoice.amount_cents, 0);

    const paymentProviderLabel = overview.payment_status.stripe_configured
      ? "Stripe secure checkout"
      : overview.payment_status.local_checkout_available
      ? "Local development checkout"
      : "Payment provider not configured";

    /* ---------------------------------------------------------------- *
     * Overview
     * ---------------------------------------------------------------- */
    const renderOverview = () => (
      <div className="space-y-3">
        <Panel>
          <div className="flex flex-wrap items-start justify-between gap-3 px-3.5 py-3.5">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[15px] font-semibold leading-tight" style={{ color: "var(--orion-text)" }}>
                  {effectiveEntitlements.effective_plan.name}
                </span>
                <StatusPill status={effectiveEntitlements.status} />
              </div>
              <div
                className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11.5px]"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                {isPaidEffective && (
                  <>
                    <span className="font-mono">
                      {formatMoney(effectiveEntitlements.effective_plan.recurring_price_cents, currency)} /{" "}
                      {effectiveEntitlements.billing_cycle === "yearly" ? "year" : "month"}
                    </span>
                    <span aria-hidden>&middot;</span>
                  </>
                )}
                <span>{renewalLabel}</span>
                <span aria-hidden>&middot;</span>
                <span className="inline-flex items-center gap-1.5">
                  <span
                    className="h-1.5 w-1.5 rounded-full"
                    style={{
                      backgroundColor:
                        effectiveEntitlements.payment_status === "paid" ? "#4CAF74" : "#D4A557",
                    }}
                  />
                  Payment {formatLabel(effectiveEntitlements.payment_status)}
                </span>
              </div>
              {effectiveEntitlements.effective_source === "free_fallback" && (
                <p className="mt-1.5 text-[11px] leading-snug text-[#D4A557]">
                  Paid subscription is inactive. Free limits are enforced; choose a plan to reactivate.
                </p>
              )}
              {subscription.cancel_at_period_end && subscription.status !== "cancelled" && (
                <p className="mt-1.5 flex items-center gap-1.5 text-[11px] leading-snug text-[#D4A557]">
                  <Clock className="h-3 w-3 shrink-0" />
                  Cancels at period end ({formatDate(subscription.current_period_end)}).
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              {canResume && (
                <button
                  type="button"
                  disabled={controlsDisabled}
                  onClick={() => void handleResumeSubscription()}
                  className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[11px] font-medium transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                  style={{
                    borderColor: "var(--orion-accent)",
                    backgroundColor: "var(--orion-accent-dim)",
                    color: "var(--orion-text)",
                  }}
                >
                  <Play className="h-3 w-3" />
                  {busy === "resume" ? "Resuming..." : "Resume"}
                </button>
              )}
              {canCancelAtPeriodEnd && (
                <button
                  type="button"
                  disabled={controlsDisabled}
                  onClick={() => void handleCancelSubscription(true)}
                  className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[11px] font-medium transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                  style={{
                    borderColor: "var(--orion-border)",
                    backgroundColor: "var(--orion-input)",
                    color: "var(--orion-text)",
                  }}
                >
                  <Ban className="h-3 w-3" />
                  {busy === "cancel-end" ? "Scheduling..." : "Cancel at period end"}
                </button>
              )}
              {canCancelImmediately && !subscription.cancel_at_period_end && (
                <button
                  type="button"
                  disabled={controlsDisabled}
                  onClick={() => void handleCancelSubscription(false)}
                  className="inline-flex items-center gap-1.5 rounded-md border border-[#5E2B2B] bg-[#2D1B1B] px-2.5 py-1.5 text-[11px] font-medium text-[#D96B6B] transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Ban className="h-3 w-3" />
                  {busy === "cancel-now" ? "Cancelling..." : "Cancel now"}
                </button>
              )}
              <button
                type="button"
                onClick={() => setActiveTab("plan")}
                className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[11px] font-semibold text-white transition hover:opacity-90"
                style={{ backgroundColor: "var(--orion-accent)" }}
              >
                <Sparkles className="h-3 w-3" />
                {isPaidEffective ? "Change plan" : "Choose a plan"}
              </button>
            </div>
          </div>

          <div
            className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t px-3.5 py-2 text-[11px]"
            style={{ borderColor: "var(--orion-border)", color: "var(--orion-text-secondary)" }}
          >
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3 w-3" style={{ color: "#4CAF74" }} />
              Desktop, Web &amp; Android included
            </span>
            <span className="inline-flex items-center gap-1.5">
              <KeyRound className="h-3 w-3" />
              BYOK: AI usage is billed by your provider
              <Link
                href="/settings?section=models"
                className="font-medium hover:underline"
                style={{ color: "var(--orion-accent)" }}
              >
                Manage keys
              </Link>
            </span>
            <span className="ml-auto inline-flex items-center gap-1.5">
              <RefreshCw className="h-3 w-3" />
              {platformSynced
                ? `${platformLabel} synced ${formatDateTime(platformSynced.synced_at)}`
                : `Entitlements v${effectiveEntitlements.version.slice(0, 8)}`}
            </span>
          </div>
        </Panel>

        <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <StatTile
            label="Repositories"
            value={String(effectiveEntitlements.limits.repository_slots)}
            hint="connected slots"
          />
          <StatTile
            label="Monthly workflows"
            value={`${usage.included_used.toLocaleString()} / ${usage.included_limit.toLocaleString()}`}
            hint={`${includedPct}% used`}
            progress={{ value: usage.included_used, max: usage.included_limit }}
          />
          <StatTile
            label="Credits available"
            value={subscription.credits_balance.toLocaleString()}
            hint="workflow credits"
          />
          <StatTile
            label="Overage spend"
            value={`${formatMoney(effectiveEntitlements.payg.overage_spent_cents, currency)} / ${formatMoney(spendCap, currency)}`}
            hint={effectiveEntitlements.payg.overage_enabled ? "capped" : "overage off"}
            progress={{
              value: effectiveEntitlements.payg.overage_spent_cents,
              max: spendCap,
              tone: paygSpentPct >= 80 ? "amber" : "accent",
            }}
            tone={paygSpentPct >= 80 ? "warning" : undefined}
          />
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <Panel className="md:col-span-2" bodyClassName="px-3.5 py-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[12px] font-semibold" style={{ color: "var(--orion-text)" }}>
                This billing period
              </h2>
              <span className="font-mono text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                {formatDate(usage.period_start)} &ndash; {formatDate(usage.period_end)}
              </span>
            </div>
            <dl className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-2 text-[11.5px] sm:grid-cols-4">
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Subscription</dt>
                <dd className="mt-0.5 font-mono" style={{ color: "var(--orion-text)" }}>
                  {formatMoney(subscription.recurring_price_cents, currency)}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Included workflows</dt>
                <dd className="mt-0.5 font-mono" style={{ color: "var(--orion-text)" }}>
                  {usage.included_used.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Credits consumed</dt>
                <dd className="mt-0.5 font-mono" style={{ color: "var(--orion-text)" }}>
                  {usage.credits_used.toLocaleString()}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Metered overage</dt>
                <dd className="mt-0.5 font-mono" style={{ color: "var(--orion-text)" }}>
                  {formatMoney(effectiveEntitlements.payg.overage_spent_cents, currency)}
                </dd>
              </div>
            </dl>
          </Panel>

          <Panel className="md:col-span-1" bodyClassName="px-3.5 py-3">
            <h2 className="text-[12px] font-semibold" style={{ color: "var(--orion-text)" }}>
              Plan limits
            </h2>
            <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Memory agents</dt>
                <dd className="font-mono" style={{ color: "var(--orion-text)" }}>
                  {effectiveEntitlements.limits.memory_agents}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Team seats</dt>
                <dd className="font-mono" style={{ color: "var(--orion-text)" }}>
                  {effectiveEntitlements.limits.team_seats}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Monitoring</dt>
                <dd style={{ color: "var(--orion-text)" }}>
                  {formatLabel(effectiveEntitlements.limits.monitoring_frequency)}
                </dd>
              </div>
              <div>
                <dt style={{ color: "var(--orion-text-secondary)" }}>Execution</dt>
                <dd className="capitalize" style={{ color: "var(--orion-text)" }}>
                  {effectiveEntitlements.limits.execution_infrastructure}
                </dd>
              </div>
            </dl>
          </Panel>
        </div>
      </div>
    );

    /* ---------------------------------------------------------------- *
     * Configure plan
     * ---------------------------------------------------------------- */
    const renderPricingSummary = () => (
      <div className="rounded-lg border p-4" style={CARD_STYLE}>
        <div className="flex items-start justify-between gap-2">
          <div>
            <h2 className="text-[12px] font-semibold" style={{ color: "var(--orion-text)" }}>
              Estimated total
            </h2>
            <p className="mt-0.5 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
              Live server quote &middot; catalog v{catalog.version}
            </p>
          </div>
          {quoteLoading && (
            <Loader2 className="mt-0.5 h-3.5 w-3.5 animate-spin" style={{ color: "var(--orion-text-secondary)" }} />
          )}
        </div>

        {quoteError && (
          <div className="mt-3 rounded-md border border-[#5E2B2B] bg-[#2D1B1B] px-2.5 py-1.5 text-[11px] text-[#D96B6B]">
            {quoteError}
          </div>
        )}

        {quote ? (
          <>
            <div className="mt-3 flex items-baseline gap-1.5">
              <span className="font-mono text-[26px] font-semibold leading-none" style={{ color: "var(--orion-text)" }}>
                {formatMoney(quote.recurring_total_cents, quote.currency)}
              </span>
              <span className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                / {quote.billing_cycle === "yearly" ? "year" : "month"}
              </span>
            </div>
            <div className="mt-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              Effective {formatMoney(quote.effective_monthly_cents, quote.currency)} / month
              {quote.billing_cycle === "yearly" && quote.discount_cents > 0
                ? ` · save ${quote.annual_discount_percent}%`
                : ""}
            </div>

            <div className="hidden sm:block">
              <h3
                className="mt-4 text-[10px] font-semibold uppercase tracking-wider"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Subscription
              </h3>
              <div className="mt-1.5 space-y-1.5">
                {quote.line_items.map((line) => (
                  <div key={line.id} className="flex items-start justify-between gap-3 text-[11px]">
                    <div className="min-w-0">
                      <div style={{ color: "var(--orion-text)" }}>{line.label}</div>
                      <div className="text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                        {line.billable_quantity > 0
                          ? `${line.billable_quantity} × ${formatMoney(line.unit_price_cents, quote.currency)}`
                          : line.id === "platform_access"
                          ? "No platform charge"
                          : "Included"}
                      </div>
                    </div>
                    <div className="shrink-0 font-mono" style={{ color: "var(--orion-text)" }}>
                      {line.monthly_amount_cents > 0
                        ? formatMoney(line.monthly_amount_cents, quote.currency)
                        : "Included"}
                    </div>
                  </div>
                ))}
              </div>

              {quote.additional_charges.length > 0 && (
                <div className="mt-2.5 space-y-1 text-[11px]">
                  {quote.additional_charges.map((charge) => (
                    <div key={charge.id} className="flex justify-between gap-2">
                      <span style={{ color: "var(--orion-text-secondary)" }}>{charge.label}</span>
                      <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                        {formatMoney(charge.amount_cents, quote.currency)}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              <div
                className="mt-3 space-y-1 border-t pt-2.5 text-[11px]"
                style={{ borderColor: "var(--orion-border)" }}
              >
                <div className="flex justify-between gap-2">
                  <span style={{ color: "var(--orion-text-secondary)" }}>Monthly subtotal</span>
                  <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                    {formatMoney(quote.monthly_subtotal_cents, quote.currency)}
                  </span>
                </div>
                {quote.billing_cycle === "yearly" && (
                  <div className="flex justify-between gap-2">
                    <span style={{ color: "var(--orion-text-secondary)" }}>{quote.months} months</span>
                    <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                      {formatMoney(quote.billing_period_subtotal_cents, quote.currency)}
                    </span>
                  </div>
                )}
                <div className="flex justify-between gap-2">
                  <span style={{ color: "var(--orion-text-secondary)" }}>
                    Annual discount
                    {quote.billing_cycle === "yearly" && quote.annual_discount_percent > 0
                      ? ` (${quote.annual_discount_percent}%)`
                      : ""}
                  </span>
                  <span className="font-mono" style={{ color: quote.discount_cents > 0 ? "#4CAF74" : "var(--orion-text)" }}>
                    -{formatMoney(quote.discount_cents, quote.currency)}
                  </span>
                </div>
                <div
                  className="flex justify-between gap-2 border-t pt-2"
                  style={{ borderColor: "var(--orion-border)" }}
                >
                  <span className="font-medium" style={{ color: "var(--orion-text)" }}>
                    Total per {quote.billing_cycle === "yearly" ? "year" : "month"}
                  </span>
                  <span className="font-mono font-semibold" style={{ color: "var(--orion-text)" }}>
                    {formatMoney(quote.recurring_total_cents, quote.currency)}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span style={{ color: "var(--orion-text-secondary)" }}>Due today</span>
                  <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                    {formatMoney(quote.total_due_today_cents, quote.currency)}
                  </span>
                </div>
              </div>
            </div>

            <div
              className="mt-3 space-y-1.5 rounded-md border p-2.5 text-[10.5px]"
              style={INSET_STYLE}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold uppercase tracking-wider" style={{ color: "var(--orion-text-secondary)" }}>
                  Metered usage
                </span>
                <span style={{ color: overageEnabled ? "#4CAF74" : "var(--orion-text-secondary)" }}>
                  {overageEnabled ? "Overage on" : "Overage off"}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: "var(--orion-text-secondary)" }}>Overage rate</span>
                <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                  {formatMoney(quote.payg.workflow_credit_unit_price_cents, quote.currency)} / workflow
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: "var(--orion-text-secondary)" }}>Monthly spend cap</span>
                <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                  {formatMoney(quote.payg.monthly_spend_cap_cents, quote.currency)}
                </span>
              </div>
              <div className="flex justify-between gap-2">
                <span style={{ color: "var(--orion-text-secondary)" }}>Prepaid credits balance</span>
                <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                  {subscription.credits_balance.toLocaleString()}
                </span>
              </div>
              <p className="pt-0.5 leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                Metered usage is billed separately from the subscription total.
              </p>
            </div>

            <div
              className="mt-3 hidden rounded-md border p-2.5 text-[10px] leading-snug sm:block"
              style={INSET_STYLE}
            >
              <div className="grid grid-cols-2 gap-x-3 gap-y-1" style={{ color: "var(--orion-text-secondary)" }}>
                <span>
                  Repos <span className="font-mono" style={{ color: "var(--orion-text)" }}>{quote.included_allowances.repository_slots}</span>
                </span>
                <span>
                  Agents <span className="font-mono" style={{ color: "var(--orion-text)" }}>{quote.included_allowances.memory_agents}</span>
                </span>
                <span>
                  Workflows{" "}
                  <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                    {quote.included_allowances.workflow_limit.toLocaleString()}
                  </span>
                </span>
                <span>
                  Seats <span className="font-mono" style={{ color: "var(--orion-text)" }}>{quote.included_allowances.team_seats}</span>
                </span>
              </div>
            </div>

            <button
              type="button"
              disabled={controlsDisabled || quoteLoading}
              onClick={() => void handleSubscribe()}
              className="mt-3 flex w-full items-center justify-center gap-1.5 rounded-md px-3 py-2 text-[11.5px] font-semibold text-white transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              style={{ backgroundColor: "var(--orion-accent)" }}
            >
              {busy === "subscribe" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              {busy === "subscribe" ? "Updating..." : ctaLabel}
            </button>
            <p className="mt-1.5 text-[10px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
              {overview.payment_status.stripe_configured
                ? "Stripe checkout opens for paid changes. Entitlements activate after verified payment."
                : overview.payment_status.local_checkout_available
                ? "Development checkout settles locally. Production requires Stripe."
                : "No payment provider configured. Paid changes are unavailable."}
            </p>

            <div className="mt-2.5 flex items-start gap-1.5 text-[10px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
              <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0" style={{ color: "var(--orion-accent)" }} />
              <span>{quote.byok.note}</span>
            </div>
          </>
        ) : (
          <div className="mt-4 space-y-2">
            <div className="h-7 w-32 animate-pulse rounded" style={{ backgroundColor: "var(--orion-input)" }} />
            <div className="h-3 w-full animate-pulse rounded" style={{ backgroundColor: "var(--orion-input)" }} />
            <div className="h-3 w-5/6 animate-pulse rounded" style={{ backgroundColor: "var(--orion-input)" }} />
            <div className="h-20 w-full animate-pulse rounded" style={{ backgroundColor: "var(--orion-input)" }} />
          </div>
        )}
      </div>
    );

    const renderPlan = () => (
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-[minmax(0,1fr)_336px]">
        <div className="min-w-0 space-y-3">
          <Panel>
            <div className="flex flex-wrap items-start justify-between gap-2 border-b px-3.5 py-3" style={{ borderColor: "var(--orion-border)" }}>
              <div className="min-w-0">
                <h2 className="text-[12px] font-semibold leading-tight" style={{ color: "var(--orion-text)" }}>
                  Plan configuration
                </h2>
                <p className="mt-0.5 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                  Select a row to change it. Prices come from the server catalog.
                </p>
              </div>
              <div
                className="flex items-center gap-0.5 rounded-md border p-0.5 text-[11px]"
                style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
                role="radiogroup"
                aria-label="Billing cycle"
              >
                {(["monthly", "yearly"] as const).map((cycle) => {
                  const active = billingCycle === cycle;
                  return (
                    <button
                      key={cycle}
                      type="button"
                      role="radio"
                      aria-checked={active}
                      disabled={controlsDisabled}
                      onClick={() => setBillingCycle(cycle)}
                      className="rounded px-2 py-1 font-medium transition disabled:cursor-not-allowed disabled:opacity-50"
                      style={{
                        backgroundColor: active ? "var(--orion-surface-selected)" : "transparent",
                        color: active ? "var(--orion-text)" : "var(--orion-text-secondary)",
                      }}
                    >
                      {cycle === "monthly"
                        ? "Monthly"
                        : catalog.annual_discount_percent > 0
                        ? `Yearly -${catalog.annual_discount_percent}%`
                        : "Yearly"}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="divide-y" style={{ borderColor: "var(--orion-border)" }}>
              <ResourceRow
                icon={<Database className="h-3.5 w-3.5" />}
                title={resources.repository_slots.label}
                summary={`${selection.repository_slots} slots · ${resources.repository_slots.included} included`}
                price={linePrice("repository_slots")}
                expanded={expandedResource === "repository_slots"}
                onToggle={() => toggleResource("repository_slots")}
                busy={false}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                      {resources.repository_slots.description}
                    </p>
                    <p className="mt-1 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                      Additional slot {formatMoney(resources.repository_slots.monthly_unit_price_cents, currency)} / month
                    </p>
                  </div>
                  <Stepper
                    ariaLabel={resources.repository_slots.label}
                    value={selection.repository_slots}
                    min={resources.repository_slots.min}
                    max={resources.repository_slots.max}
                    busy={controlsDisabled}
                    onChange={(next) => updateSelection({ repository_slots: next })}
                  />
                </div>
              </ResourceRow>

              <ResourceRow
                icon={<Gauge className="h-3.5 w-3.5" />}
                title={resources.monitoring_frequency.label}
                summary={optionLabel(resources.monitoring_frequency.options, selection.monitoring_frequency)}
                price={linePrice("monitoring_frequency")}
                expanded={expandedResource === "monitoring_frequency"}
                onToggle={() => toggleResource("monitoring_frequency")}
                busy={false}
              >
                <p className="mb-2 text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                  {resources.monitoring_frequency.description}
                </p>
                <SegmentedControl
                  ariaLabel={resources.monitoring_frequency.label}
                  options={resources.monitoring_frequency.options.map((option) => ({
                    id: option.id,
                    label: option.label,
                    price_cents: option.monthly_price_cents,
                  }))}
                  value={selection.monitoring_frequency}
                  onChange={(next) => updateSelection({ monitoring_frequency: next })}
                  busy={controlsDisabled}
                  columns={2}
                />
              </ResourceRow>

              <ResourceRow
                icon={<Database className="h-3.5 w-3.5" />}
                title={resources.memory_agents.label}
                summary={`${selection.memory_agents} agents · ${resources.memory_agents.included} included`}
                price={linePrice("memory_agents")}
                expanded={expandedResource === "memory_agents"}
                onToggle={() => toggleResource("memory_agents")}
                busy={false}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                      {resources.memory_agents.description}
                    </p>
                    <p className="mt-1 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                      Additional agent {formatMoney(resources.memory_agents.monthly_unit_price_cents, currency)} / month
                    </p>
                  </div>
                  <Stepper
                    ariaLabel={resources.memory_agents.label}
                    value={selection.memory_agents}
                    min={resources.memory_agents.min}
                    max={resources.memory_agents.max}
                    busy={controlsDisabled}
                    onChange={(next) => updateSelection({ memory_agents: next })}
                  />
                </div>
              </ResourceRow>

              <ResourceRow
                icon={<Activity className="h-3.5 w-3.5" />}
                title={resources.workflow_tier.label}
                summary={optionLabel(resources.workflow_tier.options, selection.workflow_tier)}
                price={linePrice("workflow_tier")}
                expanded={expandedResource === "workflow_tier"}
                onToggle={() => toggleResource("workflow_tier")}
                busy={false}
              >
                <p className="mb-2 text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                  {resources.workflow_tier.description}
                </p>
                <div role="radiogroup" aria-label={resources.workflow_tier.label} className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                  {resources.workflow_tier.options.map((option) => {
                    const selected = option.id === selection.workflow_tier;
                    return (
                      <button
                        key={option.id}
                        type="button"
                        role="radio"
                        aria-checked={selected}
                        disabled={controlsDisabled}
                        onClick={() => updateSelection({ workflow_tier: option.id })}
                        className="rounded-md border px-2.5 py-2 text-left transition disabled:cursor-not-allowed disabled:opacity-50"
                        style={{
                          borderColor: selected ? "var(--orion-accent)" : "var(--orion-border)",
                          backgroundColor: selected ? "var(--orion-accent-dim)" : "var(--orion-input)",
                        }}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11.5px] font-medium" style={{ color: "var(--orion-text)" }}>
                            {option.label}
                          </span>
                          {selected && <CheckCircle2 className="h-3 w-3 shrink-0" style={{ color: "var(--orion-accent)" }} />}
                        </div>
                        <div className="mt-0.5 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                          {typeof option.included_workflows === "number"
                            ? `Up to ${option.included_workflows.toLocaleString()} workflows / month`
                            : "Workflow allowance"}
                        </div>
                        <div className="mt-0.5 font-mono text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                          {option.monthly_price_cents > 0 ? `${formatMoney(option.monthly_price_cents, currency)} / month` : "Included"}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </ResourceRow>

              <ResourceRow
                icon={<Server className="h-3.5 w-3.5" />}
                title={resources.execution_infrastructure.label}
                summary={optionLabel(resources.execution_infrastructure.options, selection.execution_infrastructure)}
                price={linePrice("execution_infrastructure")}
                expanded={expandedResource === "execution_infrastructure"}
                onToggle={() => toggleResource("execution_infrastructure")}
                busy={false}
              >
                <p className="mb-2 text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                  {resources.execution_infrastructure.description}
                </p>
                <SegmentedControl
                  ariaLabel={resources.execution_infrastructure.label}
                  options={resources.execution_infrastructure.options.map((option) => ({
                    id: option.id,
                    label: option.label,
                    price_cents: option.monthly_price_cents,
                  }))}
                  value={selection.execution_infrastructure}
                  onChange={(next) => updateSelection({ execution_infrastructure: next })}
                  busy={controlsDisabled}
                />
              </ResourceRow>

              <ResourceRow
                icon={<Users className="h-3.5 w-3.5" />}
                title={resources.team_seats.label}
                summary={`${selection.team_seats} seats · ${resources.team_seats.included} included`}
                price={linePrice("team_seats")}
                expanded={expandedResource === "team_seats"}
                onToggle={() => toggleResource("team_seats")}
                busy={false}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                      {resources.team_seats.description}
                    </p>
                    <p className="mt-1 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                      Additional seat {formatMoney(resources.team_seats.monthly_unit_price_cents, currency)} / month
                    </p>
                  </div>
                  <Stepper
                    ariaLabel={resources.team_seats.label}
                    value={selection.team_seats}
                    min={resources.team_seats.min}
                    max={resources.team_seats.max}
                    busy={controlsDisabled}
                    onChange={(next) => updateSelection({ team_seats: next })}
                  />
                </div>
                <input
                  type="range"
                  min={resources.team_seats.min}
                  max={resources.team_seats.max}
                  step={1}
                  value={selection.team_seats}
                  disabled={controlsDisabled}
                  aria-label={`${resources.team_seats.label} slider`}
                  onChange={(event) => updateSelection({ team_seats: clampInt(Number(event.target.value), resources.team_seats.min, resources.team_seats.max) })}
                  className="mt-3 w-full disabled:cursor-not-allowed disabled:opacity-50"
                  style={{ accentColor: "var(--orion-accent)" }}
                />
              </ResourceRow>
            </div>
          </Panel>

          <Panel
            title="Billing options"
            description="Cycle, metered usage and prepaid credits."
            bodyClassName="divide-y"
          >
            <div className="px-3.5 py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-[11.5px] font-medium" style={{ color: "var(--orion-text)" }}>
                    <Wallet className="h-3.5 w-3.5" style={{ color: "var(--orion-text-secondary)" }} />
                    Prepaid workflow credits
                  </div>
                  <p className="mt-0.5 text-[10.5px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                    Balance {subscription.credits_balance.toLocaleString()} credits. One-time purchases, used after included workflows.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setActiveTab("usage")}
                  className="rounded-md border px-2.5 py-1.5 text-[11px] font-medium transition hover:opacity-90"
                  style={{
                    borderColor: "var(--orion-border)",
                    backgroundColor: "var(--orion-input)",
                    color: "var(--orion-text)",
                  }}
                >
                  Buy credits
                </button>
              </div>
            </div>

            <div className="px-3.5 py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-[11.5px] font-medium" style={{ color: "var(--orion-text)" }}>
                    <Gauge className="h-3.5 w-3.5" style={{ color: "var(--orion-text-secondary)" }} />
                    Pay-as-you-go overage
                  </div>
                  <p className="mt-0.5 text-[10.5px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                    {overageEnabled
                      ? "Capped overage is allowed after included workflows and credits run out."
                      : "Workflows stop when included workflows and credits run out."}
                  </p>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={overageEnabled}
                  aria-label="Pay-as-you-go overage"
                  disabled={controlsDisabled}
                  onClick={() => setOverageEnabled((prev) => !prev)}
                  className="relative h-5 w-9 shrink-0 rounded-full border transition disabled:cursor-not-allowed disabled:opacity-50"
                  style={{
                    borderColor: overageEnabled ? "var(--orion-accent)" : "var(--orion-border-strong)",
                    backgroundColor: overageEnabled ? "var(--orion-accent)" : "var(--orion-input)",
                  }}
                >
                  <span
                    className="absolute top-0.5 h-3.5 w-3.5 rounded-full transition-all"
                    style={{
                      left: overageEnabled ? "18px" : "2px",
                      backgroundColor: overageEnabled ? "#FFFFFF" : "var(--orion-text-secondary)",
                    }}
                  />
                </button>
              </div>

              <div className="mt-2.5">
                <ProgressBar
                  value={effectiveEntitlements.payg.overage_spent_cents}
                  max={spendCap}
                  tone={paygSpentPct >= 80 ? "amber" : "accent"}
                />
                <div className="mt-1 flex flex-wrap justify-between gap-1 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
                  <span>
                    {formatMoney(effectiveEntitlements.payg.overage_spent_cents, currency)} spent of{" "}
                    {formatMoney(normalizedSpendCap, currency)} cap
                  </span>
                  <span>{formatMoney(payg.workflow_credit_unit_price_cents, currency)} / workflow</span>
                </div>
              </div>

              <div className="mt-2.5 flex flex-wrap items-end justify-between gap-2">
                <label className="min-w-0 flex-1">
                  <span className="mb-1 block text-[10.5px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                    Monthly spending cap ({currency}), {formatMoney(payg.min_spend_cap_cents, currency)} &ndash;{" "}
                    {formatMoney(payg.max_spend_cap_cents, currency)}
                  </span>
                  <input
                    type="number"
                    min={payg.min_spend_cap_cents / 100}
                    max={payg.max_spend_cap_cents / 100}
                    step="0.01"
                    value={spendCapCents / 100}
                    disabled={controlsDisabled}
                    onChange={(event) => {
                      const dollars = Number(event.target.value);
                      setSpendCapCents(
                        Number.isFinite(dollars)
                          ? clampInt(Math.round(dollars * 100), payg.min_spend_cap_cents, payg.max_spend_cap_cents)
                          : payg.min_spend_cap_cents
                      );
                    }}
                    className="w-full rounded-md border px-2.5 py-1.5 font-mono text-[11px] outline-none focus:border-[var(--orion-border-strong)] disabled:cursor-not-allowed disabled:opacity-50"
                    style={{
                      borderColor: "var(--orion-border)",
                      backgroundColor: "var(--orion-input)",
                      color: "var(--orion-text)",
                    }}
                  />
                </label>
                <button
                  type="button"
                  disabled={controlsDisabled}
                  onClick={() => void handleSavePayg()}
                  className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-[11px] font-medium transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                  style={{
                    borderColor: "var(--orion-border)",
                    backgroundColor: "var(--orion-input)",
                    color: "var(--orion-text)",
                  }}
                >
                  {busy === "payg" && <Loader2 className="h-3 w-3 animate-spin" />}
                  {busy === "payg" ? "Saving..." : "Save limits"}
                </button>
              </div>
            </div>

            <div className="px-3.5 py-3">
              <div className="flex items-start gap-1.5 text-[10.5px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
                <ShieldCheck className="mt-0.5 h-3 w-3 shrink-0" style={{ color: "var(--orion-accent)" }} />
                <span>
                  Automatic top-ups are off. ORION never charges automatically; every credit purchase needs your
                  confirmation. Billing limits and caps are enforced on the backend.
                </span>
              </div>
            </div>
          </Panel>
        </div>

        <aside className="order-first min-w-0 self-start xl:order-none xl:sticky xl:top-0">{renderPricingSummary()}</aside>
      </div>
    );

    /* ---------------------------------------------------------------- *
     * Usage & credits
     * ---------------------------------------------------------------- */
    const renderUsage = () => (
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2.5 lg:grid-cols-4">
          <StatTile
            label="Included workflows"
            value={`${usage.included_used.toLocaleString()} / ${usage.included_limit.toLocaleString()}`}
            hint={`${usage.included_remaining.toLocaleString()} left`}
            progress={{ value: usage.included_used, max: usage.included_limit }}
          />
          <StatTile label="Credits used" value={usage.credits_used.toLocaleString()} hint="this period" />
          <StatTile label="Overage workflows" value={usage.overage_used.toLocaleString()} hint="this period" />
          <StatTile
            label="Overage spend"
            value={formatMoney(usage.overage_spend_cents, currency)}
            hint={`${paygSpentPct}% of cap`}
            progress={{ value: usage.overage_spend_cents, max: spendCap, tone: paygSpentPct >= 80 ? "amber" : "accent" }}
            tone={paygSpentPct >= 80 ? "warning" : undefined}
          />
        </div>

        {overageEnabled && paygSpentPct >= 80 && (
          <div className="flex items-start gap-2 rounded-lg border border-[#523B28] bg-[#332519] px-3 py-2 text-[11px] text-[#D4A557]">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              Overage spend reached {paygSpentPct}% of your {formatMoney(spendCap, currency)} cap. New workflows stop at
              the cap.
            </span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <Panel
            title="Buy workflow credits"
            description={`1 credit = ${formatMoney(payg.workflow_credit_unit_price_cents, currency)}. Used after included workflows.`}
            bodyClassName="px-3.5 py-3"
          >
            <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              <span>Current balance</span>
              <span className="font-mono text-[12px]" style={{ color: "var(--orion-text)" }}>
                {subscription.credits_balance.toLocaleString()}
              </span>
            </div>
            <label className="mt-2.5 block">
              <span className="mb-1 block text-[10.5px] font-medium" style={{ color: "var(--orion-text-secondary)" }}>
                Credits to purchase ({payg.min_credits.toLocaleString()} &ndash; {payg.max_credits.toLocaleString()})
              </span>
              <input
                type="number"
                min={0}
                max={payg.max_credits}
                step={1}
                value={creditsToPurchase}
                disabled={controlsDisabled}
                onChange={(event) => {
                  const next = Math.max(0, Math.floor(Number(event.target.value) || 0));
                  setCreditsToPurchase(Math.min(payg.max_credits, next));
                  setCreditsIdempotencyKey(newIdempotencyKey());
                }}
                className="w-full rounded-md border px-2.5 py-1.5 font-mono text-[11px] outline-none focus:border-[var(--orion-border-strong)] disabled:cursor-not-allowed disabled:opacity-50"
                style={{
                  borderColor: "var(--orion-border)",
                  backgroundColor: "var(--orion-input)",
                  color: "var(--orion-text)",
                }}
              />
            </label>
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10.5px]">
              <span style={{ color: creditsToPurchase > 0 && !creditsValid ? "#D4A557" : "var(--orion-text-secondary)" }}>
                {creditsToPurchase > 0 && creditsToPurchase < payg.min_credits
                  ? `Minimum is ${payg.min_credits} credits.`
                  : creditsToPurchase > 0
                  ? `One-time total ${formatMoney(creditsCostCents, currency)}`
                  : "Automatic top-ups are off."}
              </span>
              <button
                type="button"
                disabled={controlsDisabled || !creditsValid || creditsToPurchase <= 0}
                onClick={() => void handleBuyCredits()}
                className="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[11px] font-semibold text-white transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                style={{ backgroundColor: "var(--orion-accent)" }}
              >
                {busy === "credits" ? <Loader2 className="h-3 w-3 animate-spin" /> : <Wallet className="h-3 w-3" />}
                {busy === "credits"
                  ? "Processing..."
                  : creditsValid && creditsToPurchase > 0
                  ? `Buy ${creditsToPurchase.toLocaleString()}`
                  : "Buy credits"}
              </button>
            </div>
          </Panel>

          <Panel title="Spending limit" description="Hard cap enforced by the billing service." bodyClassName="px-3.5 py-3">
            <div className="flex items-center justify-between gap-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              <span>Overage permission</span>
              <span style={{ color: overageEnabled ? "#4CAF74" : "var(--orion-text-secondary)" }}>
                {overageEnabled ? "Allowed" : "Off"}
              </span>
            </div>
            <div className="mt-1 flex items-center justify-between gap-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              <span>Monthly cap</span>
              <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                {formatMoney(spendCap, currency)}
              </span>
            </div>
            <div className="mt-1 flex items-center justify-between gap-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              <span>Remaining</span>
              <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                {formatMoney(effectiveEntitlements.payg.overage_remaining_cents, currency)}
              </span>
            </div>
            <div className="mt-2">
              <ProgressBar
                value={effectiveEntitlements.payg.overage_spent_cents}
                max={spendCap}
                tone={paygSpentPct >= 80 ? "amber" : "accent"}
              />
            </div>
            <button
              type="button"
              onClick={() => setActiveTab("plan")}
              className="mt-2.5 rounded-md border px-2.5 py-1.5 text-[11px] font-medium transition hover:opacity-90"
              style={{
                borderColor: "var(--orion-border)",
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
              }}
            >
              Adjust in Configure Plan
            </button>
          </Panel>
        </div>

        <Panel
          title="Consumption history"
          description={`Current period ${formatDate(usage.period_start)} – ${formatDate(usage.period_end)}.`}
          bodyClassName="overflow-x-auto"
        >
          {usageHistory && usageHistory.periods.length > 0 ? (
            <table className="w-full text-left text-[11px]">
              <thead style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text-secondary)" }}>
                <tr>
                  <th className="px-3 py-2 font-medium">Billing period</th>
                  <th className="px-3 py-2 font-medium">Included</th>
                  <th className="px-3 py-2 font-medium">Credits</th>
                  <th className="px-3 py-2 font-medium">Overage</th>
                  <th className="px-3 py-2 font-medium">Overage spend</th>
                </tr>
              </thead>
              <tbody>
                {usageHistory.periods.slice(0, 6).map((period) => (
                  <tr key={period.id} className="border-t" style={{ borderColor: "var(--orion-border)" }}>
                    <td className="whitespace-nowrap px-3 py-2" style={{ color: "var(--orion-text)" }}>
                      {formatDate(period.period_start)} &ndash; {formatDate(period.period_end)}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {period.included_used.toLocaleString()} / {period.included_limit.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {period.credits_used.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {period.overage_used.toLocaleString()}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {formatMoney(period.overage_spend_cents, currency)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="px-3 py-4 text-center text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              No completed billing periods yet. History appears after the first period ends.
            </p>
          )}
        </Panel>
      </div>
    );

    /* ---------------------------------------------------------------- *
     * Invoices
     * ---------------------------------------------------------------- */
    const renderInvoices = () => (
      <div className="space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          <StatTile label="Total paid" value={formatMoney(totalPaidCents, currency)} hint="all invoices" />
          <StatTile label="Invoices" value={String(overview.invoices.length)} hint="on record" />
          <StatTile
            label="Payment method"
            value={overview.payment_status.stripe_configured ? "Stripe" : overview.payment_status.local_checkout_available ? "Local" : "None"}
            hint={overview.payment_status.stripe_configured ? "cards handled by Stripe" : paymentProviderLabel}
          />
        </div>

        <Panel title="Invoices" description="Download a text receipt for each invoice." bodyClassName="overflow-x-auto">
          <table className="w-full text-left text-[11px]">
            <thead style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text-secondary)" }}>
              <tr>
                <th className="px-3 py-2 font-medium">Invoice</th>
                <th className="px-3 py-2 font-medium">Date</th>
                <th className="px-3 py-2 font-medium">Description</th>
                <th className="px-3 py-2 font-medium">Amount</th>
                <th className="px-3 py-2 font-medium">Status</th>
                <th className="px-3 py-2 text-right font-medium">Download</th>
              </tr>
            </thead>
            <tbody>
              {overview.invoices.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-3 py-4 text-center" style={{ color: "var(--orion-text-secondary)" }}>
                    No invoices yet. Paid subscriptions and credit purchases appear here.
                  </td>
                </tr>
              ) : (
                overview.invoices.map((invoice) => (
                  <tr key={invoice.id} className="border-t" style={{ borderColor: "var(--orion-border)" }}>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {invoice.number}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2" style={{ color: "var(--orion-text-secondary)" }}>
                      {formatDate(invoice.created_at)}
                    </td>
                    <td className="px-3 py-2" style={{ color: "var(--orion-text)" }}>
                      {invoice.description}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {formatMoney(invoice.amount_cents, invoice.currency)}
                    </td>
                    <td className="px-3 py-2">
                      <StatusPill status={invoice.status} />
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button
                        type="button"
                        onClick={() => void handleDownloadInvoice(invoice)}
                        className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[10.5px] font-medium transition hover:opacity-90"
                        style={{
                          borderColor: "var(--orion-border)",
                          backgroundColor: "var(--orion-input)",
                          color: "var(--orion-text)",
                        }}
                      >
                        <Download className="h-3 w-3" />
                        Download
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </Panel>

        <Panel title="Payments" description="Server-recorded payment attempts." bodyClassName="overflow-x-auto">
          <table className="w-full text-left text-[11px]">
            <thead style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text-secondary)" }}>
              <tr>
                <th className="px-3 py-2 font-medium">Date</th>
                <th className="px-3 py-2 font-medium">Description</th>
                <th className="px-3 py-2 font-medium">Provider</th>
                <th className="px-3 py-2 font-medium">Amount</th>
                <th className="px-3 py-2 font-medium">Status</th>
              </tr>
            </thead>
            <tbody>
              {overview.payments.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-3 py-4 text-center" style={{ color: "var(--orion-text-secondary)" }}>
                    No payments recorded for this workspace yet.
                  </td>
                </tr>
              ) : (
                overview.payments.map((payment) => (
                  <tr key={payment.id} className="border-t" style={{ borderColor: "var(--orion-border)" }}>
                    <td className="whitespace-nowrap px-3 py-2" style={{ color: "var(--orion-text-secondary)" }}>
                      {formatDate(payment.created_at)}
                    </td>
                    <td className="px-3 py-2" style={{ color: "var(--orion-text)" }}>
                      <div>{payment.description}</div>
                      {payment.failure_reason && (
                        <div className="mt-0.5 text-[10px] text-[#D96B6B]">{payment.failure_reason}</div>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono uppercase" style={{ color: "var(--orion-text-secondary)" }}>
                      {payment.provider}
                    </td>
                    <td className="px-3 py-2 font-mono" style={{ color: "var(--orion-text)" }}>
                      {formatMoney(payment.amount_cents, payment.currency)}
                    </td>
                    <td className="px-3 py-2">
                      <StatusPill status={payment.status} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </Panel>

        {overview.events.length > 0 && (
          <Panel title="Billing activity" bodyClassName="divide-y" description="Ledger events for this workspace.">
            {overview.events.slice(0, 10).map((event) => (
              <div
                key={event.id}
                className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2 text-[11px]"
                style={{ borderColor: "var(--orion-border)" }}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <Activity className="h-3 w-3 shrink-0" style={{ color: "var(--orion-text-secondary)" }} />
                  <span style={{ color: "var(--orion-text)" }}>{formatLabel(event.event_type)}</span>
                  {event.units !== 0 && (
                    <span className="font-mono text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                      {event.units > 0 ? "+" : ""}
                      {event.units} units
                    </span>
                  )}
                  {event.amount_cents !== 0 && (
                    <span className="font-mono text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                      {formatMoney(event.amount_cents, currency)}
                    </span>
                  )}
                </div>
                <span className="text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                  {formatDateTime(event.created_at)}
                </span>
              </div>
            ))}
          </Panel>
        )}

        <Panel title="Payment method" bodyClassName="px-3.5 py-3">
          <div className="flex items-start gap-2">
            <CreditCard className="mt-0.5 h-3.5 w-3.5 shrink-0" style={{ color: "var(--orion-text-secondary)" }} />
            <div className="min-w-0 text-[11px] leading-snug" style={{ color: "var(--orion-text-secondary)" }}>
              <p>
                {overview.payment_status.stripe_configured
                  ? "Cards and payment details are handled by Stripe. ORION does not store card numbers."
                  : overview.payment_status.local_checkout_available
                  ? "This development deployment uses the local checkout. Card details are not stored."
                  : "No payment provider is configured. Add Stripe configuration on the server to accept payments."}
              </p>
              <p className="mt-1">
                Cancellation and plan changes are managed from the Overview tab. Updates sync to Desktop, Web and
                Android.
              </p>
            </div>
          </div>
        </Panel>
      </div>
    );

    return (
      <div key={activeTab} id={`billing-panel-${activeTab}`} role="tabpanel" className="orion-tab-panel">
        {!canManage && (
          <div className="mb-3 rounded-lg border border-[#523B28] bg-[#332519] px-3 py-2 text-[11px] text-[#D4A557]">
            You can review this workspace&apos;s plan, usage and invoices. Subscription, credits and pay-as-you-go
            changes require a workspace admin.
          </div>
        )}
        {activeTab === "overview" && renderOverview()}
        {activeTab === "plan" && renderPlan()}
        {activeTab === "usage" && renderUsage()}
        {activeTab === "invoices" && renderInvoices()}
      </div>
    );
  };

  return (
    <div
      className="flex h-full w-full flex-1 flex-col overflow-hidden"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <PageHeader
        title="Subscription & Billing"
        subtitle="Plan, usage, credits and invoices"
        actions={
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading || busy !== null}
            className="flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            style={{
              backgroundColor: "var(--orion-input)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text)",
            }}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        }
      />

      <div
        role="tablist"
        aria-label="Subscription and billing sections"
        className="flex shrink-0 gap-1 overflow-x-auto border-b px-4 sm:px-6"
        style={{ borderColor: "var(--orion-border)" }}
      >
        {TABS.map((tab) => {
          const active = tab.id === activeTab;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              id={`billing-tab-${tab.id}`}
              aria-selected={active}
              aria-controls={`billing-panel-${tab.id}`}
              onClick={() => setActiveTab(tab.id)}
              className={`relative -mb-px shrink-0 border-b-2 px-2.5 py-2 text-[12px] font-medium transition-colors ${
                active ? "" : "hover:text-[var(--orion-text)]"
              }`}
              style={{
                borderColor: active ? "var(--orion-accent)" : "transparent",
                color: active ? "var(--orion-text)" : "var(--orion-text-secondary)",
                backgroundColor: "transparent",
              }}
            >
              {tab.label}
              {tab.id === "invoices" && overview && overview.invoices.length > 0 && (
                <span
                  className="ml-1.5 rounded px-1 py-0.5 font-mono text-[9.5px] leading-none"
                  style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text-secondary)" }}
                >
                  {overview.invoices.length}
                </span>
              )}
            </button>
          );
        })}
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4 sm:px-6">
        <div className="mx-auto max-w-[1120px] space-y-3">
          {error && (
            <div className="flex items-start justify-between gap-3 rounded-lg border border-[#5E2B2B] bg-[#2D1B1B] px-3 py-2 text-[11.5px] text-[#D96B6B]">
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{error}</span>
              </div>
              <button type="button" onClick={() => setError(null)} aria-label="Dismiss error" className="shrink-0 text-sm">
                &times;
              </button>
            </div>
          )}
          {notice && (
            <div className="flex items-start justify-between gap-3 rounded-lg border border-[#2F5E3A] bg-[#1E3524] px-3 py-2 text-[11.5px] text-[#4CAF74]">
              <div className="flex items-start gap-2">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{notice}</span>
              </div>
              <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss notice" className="shrink-0 text-sm">
                &times;
              </button>
            </div>
          )}

          {renderContent()}
        </div>
      </div>
    </div>
  );
}
