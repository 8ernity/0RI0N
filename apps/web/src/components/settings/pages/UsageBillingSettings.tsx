"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Info, Loader2, Sparkles } from "lucide-react";
import { api } from "../../../lib/api-client";
import { UsageSummary } from "../../../types/settings";
import { SettingsRow, SettingsSection } from "../SettingsPrimitives";

function formatLabel(value: string): string {
  return value
    .replace(/[._-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function formatMoney(cents: number): string {
  return `$${(cents / 100).toFixed(2)}`;
}

export function UsageBillingSettings({ highlightId }: { highlightId?: string | null }) {
  const [usage, setUsage] = useState<UsageSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .getUsageSummary()
      .then(setUsage)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load usage summary."))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="py-8 flex items-center gap-2 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" /> Loading measured usage...
      </div>
    );
  }

  if (error || !usage) {
    return (
      <div
        className="my-4 rounded-lg px-3.5 py-2.5 text-[13px]"
        style={{ backgroundColor: "rgba(217, 107, 107, 0.14)", color: "#D96B6B" }}
      >
        {error || "Usage metrics are unavailable right now."}
      </div>
    );
  }

  const billing = usage.billing ?? null;

  return (
    <div>
      <div
        className="mb-4 flex items-start gap-2.5 rounded-lg px-3.5 py-2.5 text-[12.5px]"
        style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
      >
        <Info className="h-4 w-4 shrink-0 mt-0.5" style={{ color: "var(--orion-accent)" }} />
        <span style={{ color: "var(--orion-text-secondary)" }}>{usage.notice}</span>
      </div>

      <SettingsSection title="Measured Activity" description="Actual execution metrics recorded in your workspace database.">
        <SettingsRow
          id="usage-summary"
          highlighted={highlightId === "usage-summary"}
          label="Tasks & Execution Runs"
          description="Autonomous tasks and execution attempts across your workspaces."
        >
          <span className="font-mono text-[13px]">
            {usage.tasks_total} tasks / {usage.runs_total} runs
          </span>
        </SettingsRow>

        <SettingsRow label="Security Scans Executed" description="Total continuous and manual scans persisted.">
          <span className="font-mono text-[13px]">{usage.security_scans_total}</span>
        </SettingsRow>

        <SettingsRow label="Conversations & Messages" description="Interactive sessions and recorded turns.">
          <span className="font-mono text-[13px]">
            {usage.sessions_total} sessions / {usage.messages_total} messages
          </span>
        </SettingsRow>

        <SettingsRow label="Measured Run Cost" description="Sum of recorded provider cost estimates attached to autonomous runs.">
          <span className="font-mono text-[13px]">${usage.measured_cost_usd.toFixed(4)}</span>
        </SettingsRow>

        <SettingsRow label="Workspace AI Budget Cap" description="Configured target cap in Autonomous Agents settings.">
          <span className="font-mono text-[13px]">
            {usage.budget_limit_usd !== null && usage.budget_limit_usd !== undefined
              ? `$${usage.budget_limit_usd.toFixed(2)}`
              : "Not configured"}
          </span>
        </SettingsRow>

        <SettingsRow label="Token Consumption Ledger" description="Per-user aggregate token telemetry.">
          <span className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
            {usage.token_usage_tracked ? "Tracked" : "Not persisted per account (only run-level cost recorded)"}
          </span>
        </SettingsRow>
      </SettingsSection>

      <SettingsSection
        title="Subscription & Billing"
        description="Workspace plan, allowance usage, pay-as-you-go controls, invoices, and payment status."
      >
        <SettingsRow
          label="Current Plan"
          description="Effective workspace plan from the backend subscription catalog."
        >
          <div className="flex flex-wrap items-center justify-end gap-2">
            <span className="font-medium text-[13px]" style={{ color: "var(--orion-text)" }}>
              {billing?.plan_name || usage.plan || "Free"}
            </span>
            <span
              className="rounded-md px-2.5 py-1 text-xs"
              style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text-secondary)" }}
            >
              {billing ? formatLabel(billing.status) : "Loading"}
            </span>
          </div>
        </SettingsRow>

        {billing && (
          <>
            <SettingsRow label="Payment Status" description="Latest verified payment or subscription state.">
              <span className="font-mono text-[12.5px]">{formatLabel(billing.payment_status)}</span>
            </SettingsRow>

            <SettingsRow label="Monthly Workflow Allowance" description="Workflows consumed in the current billing period.">
              <span className="font-mono text-[13px]">
                {billing.workflows_used.toLocaleString()} / {billing.workflow_limit.toLocaleString()}
              </span>
            </SettingsRow>

            <SettingsRow label="Workflow Credits & Pay-as-you-go" description="Credits available for additional workflows beyond the monthly allowance.">
              <span className="text-right font-mono text-[12.5px]">
                {billing.credits_balance.toLocaleString()} credits
                <span className="block text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                  Overage {billing.overage_enabled ? "allowed" : "disabled"} · cap{" "}
                  {formatMoney(billing.monthly_spend_cap_cents)}
                </span>
              </span>
            </SettingsRow>
          </>
        )}

        <SettingsRow
          label="Plan, Credits & Invoices"
          description="Configure repository slots, monitoring, memory agents, workflow limits, execution infrastructure, seats, credits, and payment methods."
        >
          <Link
            href="/billing"
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white transition hover:opacity-90"
            style={{ backgroundColor: "var(--orion-accent)" }}
          >
            <Sparkles className="h-3.5 w-3.5" />
            Open Subscription &amp; Billing
          </Link>
        </SettingsRow>

        <SettingsRow
          label="AI Provider Keys (BYOK)"
          description="AI provider token costs are supplied by you and billed directly by your provider, separate from ORION charges."
        >
          <Link
            href="/settings?section=models"
            className="text-xs font-medium hover:underline"
            style={{ color: "var(--orion-accent)" }}
          >
            Manage AI provider keys
          </Link>
        </SettingsRow>
      </SettingsSection>
    </div>
  );
}
