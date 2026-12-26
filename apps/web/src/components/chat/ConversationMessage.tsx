"use client";

import React, { useState } from "react";
import Image from "next/image";
import {
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  GitCompare,
  GitPullRequest,
  Loader2,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { parseServerDate } from "../../lib/datetime";
import { ChatDraftPrProposal, MessageRecord, MonitoringAlertPayload } from "../../types/contracts";
import { MarkdownView } from "../common/MarkdownView";
import { AgentSteps } from "./AgentSteps";
import { MessageImages } from "./MessageImages";

interface ConversationMessageProps {
  message: MessageRecord;
  timestampFormat?: "relative" | "absolute_24h" | "absolute_12h";
  onMessageUpdated?: (updated: MessageRecord) => void;
  onMessageAppended?: (reply: MessageRecord) => void;
  /** Opens the Changes panel (optionally on one file) from the agent steps. */
  onShowDiff?: (path?: string) => void;
  /** Model picked in the composer; used when the fix button runs the agent. */
  model?: string;
}

function ChatDraftPrCard({
  message,
  proposal,
  onMessageUpdated,
  onShowDiff,
}: {
  message: MessageRecord;
  proposal: ChatDraftPrProposal;
  onMessageUpdated?: (updated: MessageRecord) => void;
  onShowDiff?: (path?: string) => void;
}) {
  const [busyDecision, setBusyDecision] = useState<"approve" | "reject" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const decide = async (decision: "approve" | "reject") => {
    setActionError(null);
    setBusyDecision(decision);
    try {
      const updated = await api.decideChatDraftPr(message.session_id, message.id, decision);
      onMessageUpdated?.(updated);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to process Draft PR decision.");
    } finally {
      setBusyDecision(null);
    }
  };

  const isPending = proposal.status === "pending_approval";
  const isOpened = proposal.status === "opened";

  return (
    <div
      className="mt-3.5 rounded-xl border p-3.5 text-[13px] space-y-2.5"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: isOpened ? "rgba(76, 175, 116, 0.45)" : "var(--orion-border)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <GitPullRequest
            className="h-4 w-4 shrink-0"
            style={{ color: isOpened ? "#4CAF74" : "var(--orion-accent)" }}
          />
          <span className="font-semibold truncate" style={{ color: "var(--orion-text)" }}>
            {proposal.title}
          </span>
        </div>
        <span
          className="rounded-full px-2 py-0.5 text-[11px] font-medium shrink-0"
          style={{
            backgroundColor: isOpened
              ? "rgba(76, 175, 116, 0.14)"
              : isPending
                ? "rgba(212, 165, 87, 0.14)"
                : "rgba(150, 150, 150, 0.14)",
            color: isOpened ? "#4CAF74" : isPending ? "#D4A557" : "var(--orion-text-secondary)",
          }}
        >
          {isOpened
            ? `Draft PR #${proposal.pr_number ?? ""}`
            : isPending
              ? "Awaiting Approval"
              : "Rejected"}
        </span>
      </div>

      <div className="text-[12px] flex flex-wrap items-center gap-2" style={{ color: "var(--orion-text-secondary)" }}>
        <span className="font-mono">{proposal.repo_full_name}</span>
        <span>•</span>
        <span className="font-mono">
          {proposal.head_branch} → {proposal.base_branch}
        </span>
      </div>

      {proposal.files?.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {proposal.files.map((f) => {
            const style = {
              backgroundColor: "var(--orion-bg)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text)",
            };
            const content = (
              <>
                <span className="opacity-70">{f.status}</span>
                <span>{f.path}</span>
              </>
            );
            return onShowDiff ? (
              <button
                key={f.path}
                type="button"
                onClick={() => onShowDiff(f.path)}
                title="Show this file's changes"
                className="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] cursor-pointer hover:bg-[var(--orion-surface-hover)]"
                style={style}
              >
                {content}
              </button>
            ) : (
              <span
                key={f.path}
                className="inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px]"
                style={style}
              >
                {content}
              </span>
            );
          })}        </div>
      )}

      {onShowDiff && (proposal.diff_preview || proposal.files?.length > 0) && (
        <button
          type="button"
          onClick={() => onShowDiff()}
          className="inline-flex items-center gap-1.5 text-[12px] hover:underline cursor-pointer"
          style={{ color: "var(--orion-text-secondary)" }}
        >
          <GitCompare className="h-3.5 w-3.5" />
          <span>Show git diff</span>
        </button>
      )}
      {actionError && (
        <div className="rounded-lg border border-[#D96B6B]/40 bg-[#D96B6B]/10 px-3 py-2 text-[12px] text-[#D96B6B]">
          {actionError}
        </div>
      )}

      {isPending && (
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <button
            type="button"
            disabled={busyDecision !== null}
            onClick={() => void decide("approve")}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium cursor-pointer disabled:opacity-50 transition"
            style={{
              backgroundColor: "var(--orion-accent)",
              color: "var(--orion-accent-foreground)",
            }}
          >
            {busyDecision === "approve" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5" />
            )}
            <span>{busyDecision === "approve" ? "Opening Draft PR..." : "Approve & Open Draft PR"}</span>
          </button>
          <button
            type="button"
            disabled={busyDecision !== null}
            onClick={() => void decide("reject")}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[12.5px] font-medium cursor-pointer disabled:opacity-50 hover:bg-[var(--orion-surface-hover)] transition"
            style={{
              backgroundColor: "var(--orion-bg)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text-secondary)",
            }}
          >
            {busyDecision === "reject" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            <span>Reject</span>
          </button>
        </div>
      )}

      {isOpened && proposal.pr_url && (
        <div className="pt-0.5">
          <a
            href={proposal.pr_url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1.5 text-[12.5px] font-medium hover:underline"
            style={{ color: "#4CAF74" }}
          >
            <span>Open Draft PR #{proposal.pr_number} on GitHub</span>
            <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      )}
    </div>
  );
}

function MonitoringAlertCard({
  message,
  alert,
  model,
  onMessageUpdated,
  onMessageAppended,
}: {
  message: MessageRecord;
  alert: MonitoringAlertPayload;
  model?: string;
  onMessageUpdated?: (updated: MessageRecord) => void;
  onMessageAppended?: (reply: MessageRecord) => void;
}) {
  const [fixing, setFixing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleFixWithOrion = async () => {
    setFixing(true);
    setError(null);
    try {
      const res = await api.fixMonitoringVulnerabilities(message.session_id, message.id, model);
      onMessageUpdated?.(res.alert_message);
      onMessageAppended?.(res.reply_message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start ORION vulnerability remediation.");
    } finally {
      setFixing(false);
    }
  };

  const isDetected = alert.status === "detected";
  const hasCritical = (alert.critical_count || 0) > 0;

  return (
    <div
      className="mt-3.5 rounded-xl border p-3.5 text-[13px] space-y-2.5"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: isDetected
          ? hasCritical
            ? "rgba(239, 68, 68, 0.45)"
            : "rgba(245, 158, 11, 0.45)"
          : "rgba(76, 175, 116, 0.45)",
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <ShieldAlert
            className="h-4 w-4 shrink-0"
            style={{ color: isDetected ? (hasCritical ? "#EF4444" : "#F59E0B") : "#4CAF74" }}
          />
          <span className="font-semibold truncate" style={{ color: "var(--orion-text)" }}>
            {alert.repo_full_name} · {alert.findings_count} vulnerability finding{alert.findings_count === 1 ? "" : "s"}
          </span>
        </div>
        <span
          className="rounded-full px-2 py-0.5 text-[11px] font-medium shrink-0"
          style={{
            backgroundColor: isDetected
              ? hasCritical
                ? "rgba(239, 68, 68, 0.14)"
                : "rgba(245, 158, 11, 0.14)"
              : "rgba(76, 175, 116, 0.14)",
            color: isDetected ? (hasCritical ? "#EF4444" : "#F59E0B") : "#4CAF74",
          }}
        >
          {isDetected ? "Action Recommended" : alert.status === "resolved" ? "Resolved" : "Fix Prepared"}
        </span>
      </div>

      {error && (
        <div className="rounded-lg border px-2.5 py-1.5 text-[12px]" style={{ borderColor: "rgba(239, 68, 68, 0.45)", color: "#EF4444" }}>
          {error}
        </div>
      )}

      {isDetected && (
        <div className="flex items-center gap-2 pt-0.5">
          <button
            type="button"
            disabled={fixing}
            onClick={() => void handleFixWithOrion()}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[12.5px] font-medium text-white transition cursor-pointer disabled:opacity-50"
            style={{ backgroundColor: "var(--orion-accent)" }}
          >
            {fixing ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Analyzing &amp; Preparing Fix...</span>
              </>
            ) : (
              <>
                <ShieldAlert className="h-3.5 w-3.5" />
                <span>Fix with ORION</span>
              </>
            )}
          </button>
        </div>
      )}
    </div>
  );
}

function GeniffyMemoryBadge({
  memory,
}: {
  memory: NonNullable<NonNullable<MessageRecord["verification_json"]>["geniffy_memory"]>;
}) {
  const [expanded, setExpanded] = useState(false);
  const count = memory.memory_count ?? 0;
  const degraded = Boolean(memory.degraded);
  if (!degraded && !memory.briefing_present && count === 0) {
    return null;
  }

  return (
    <div
      className="mb-2.5 rounded-lg border px-3 py-2 text-[12px]"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: degraded ? "rgba(230, 162, 60, 0.35)" : "rgba(76, 175, 116, 0.32)",
      }}
    >
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 text-left cursor-pointer"
      >
        <div className="flex items-center gap-2 min-w-0">
          <Brain className="h-3.5 w-3.5 shrink-0" style={{ color: degraded ? "#E6A23C" : "#4CAF74" }} />
          <span className="font-medium truncate" style={{ color: "var(--orion-text)" }}>
            {degraded
              ? "Geniffy Semantic Memory Unavailable — running without cross-session history"
              : `Geniffy Shared Memory (${count} retrieved${memory.briefing_present ? " · briefing loaded" : ""})`}
          </span>
        </div>
        <span className="shrink-0 inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
          <span>Source: Geniffy</span>
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </span>
      </button>

      {expanded && (
        <div className="mt-2 space-y-1.5 pt-2 border-t border-white/5 text-[11.5px]" style={{ color: "var(--orion-text-secondary)" }}>
          {degraded ? (
            <div>{memory.degraded_reason || "Geniffy could not be reached for this turn."}</div>
          ) : (
            <>
              <div className="flex flex-wrap gap-2">
                <span>Scopes: {(memory.scopes_queried || []).join(", ") || "repository"}</span>
                {Boolean(memory.failed_attempts_count) && (
                  <span className="text-amber-300">Failed approaches noted: {memory.failed_attempts_count}</span>
                )}
                {Boolean(memory.verified_fixes_count) && (
                  <span className="text-emerald-400">Verified fixes: {memory.verified_fixes_count}</span>
                )}
                {Boolean(memory.handoffs_count) && (
                  <span>Handoffs: {memory.handoffs_count}</span>
                )}
              </div>
              {memory.briefing_preview && (
                <div className="rounded px-2.5 py-1.5 whitespace-pre-wrap" style={{ backgroundColor: "var(--orion-bg)" }}>
                  {memory.briefing_preview}
                </div>
              )}
              {memory.sources && memory.sources.length > 0 && (
                <ul className="space-y-1">
                  {memory.sources.map((src, idx) => (
                    <li key={`${src.id || idx}`} className="truncate font-mono text-[11px]">
                      • [{src.scope || "repository"} · {src.event_type || "memory"} · {src.verification || "historical"}] {src.title}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

export function ConversationMessage({
  message,
  timestampFormat = "relative",
  onMessageUpdated,
  onMessageAppended,
  onShowDiff,
  model,
}: ConversationMessageProps) {
  const isUser = message.role === "user";

  if (isUser) {
    return (
      <div className="flex w-full justify-end">
        <div
          className="max-w-[78%] rounded-2xl px-4 py-2.5 text-[14.5px] leading-[1.6] select-text"
          style={{
            backgroundColor: "var(--orion-input)",
            color: "var(--orion-text)",
          }}
        >
          {message.attachments && message.attachments.length > 0 && (
            <div className={message.content.trim() ? "mb-2" : ""}>
              <MessageImages sessionId={message.session_id} attachments={message.attachments} />
            </div>
          )}
          {message.content.trim() && <div className="whitespace-pre-wrap break-words">{message.content}</div>}
        </div>
      </div>
    );
  }

  return (
    <div className="flex w-full items-start gap-3.5 text-[14.5px] leading-[1.6]">
      <div
        className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border"
        style={{
          backgroundColor: "var(--orion-surface)",
          borderColor: "var(--orion-border)",
        }}
      >
        <Image
          unoptimized
          width={18}
          height={18}
          src="/logo.png"
          alt="ORION"
          className="h-4.5 w-4.5 object-contain"
        />
      </div>
      <div className="min-w-0 flex-1">
        <div className="mb-1.5 flex items-center gap-2">
          <span className="text-[12.5px] font-semibold" style={{ color: "var(--orion-text)" }}>
            ORION
          </span>
          <span className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
            {parseServerDate(message.created_at).toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
              hour12: timestampFormat === "absolute_12h",
            })}
          </span>
        </div>

        <AgentSteps message={message} onShowDiff={onShowDiff} />
        {message.verification_json?.geniffy_memory && (
          <GeniffyMemoryBadge memory={message.verification_json.geniffy_memory} />
        )}
        <MarkdownView content={message.content} />
        {message.verification_json?.monitoring_alert && (
          <MonitoringAlertCard
            message={message}
            alert={message.verification_json.monitoring_alert}
            model={model}
            onMessageUpdated={onMessageUpdated}
            onMessageAppended={onMessageAppended}
          />
        )}
        {message.verification_json?.draft_pr_proposal && (
          <ChatDraftPrCard
            message={message}
            proposal={message.verification_json.draft_pr_proposal}
            onMessageUpdated={onMessageUpdated}
            onShowDiff={onShowDiff}
          />
        )}
      </div>
    </div>
  );
}
