"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Compass,
  GitCompare,
  GitPullRequest,
  Pencil,
  ShieldCheck,
  Terminal as TerminalIcon,
  Wrench,
  X,
} from "lucide-react";
import {
  ActivityItem,
  ActivityStep,
  buildActivitySteps,
  editedPaths,
  formatDuration,
  hasWorkspaceEdits,
  StepKind,
  toolCallsOf,
} from "../../lib/activity";
import type { MessageRecord } from "../../types/contracts";
import { ErrorBoundary } from "../common/ErrorBoundary";

interface AgentStepsProps {
  message: MessageRecord;
  /** Opens the Changes panel, optionally on one file. */
  onShowDiff?: (path?: string) => void;
}

const KIND_ICON: Record<StepKind, React.ComponentType<{ className?: string; style?: React.CSSProperties }>> = {
  explore: Compass,
  scan: ShieldCheck,
  edit: Pencil,
  command: TerminalIcon,
  verify: Check,
  review: GitCompare,
  deliver: GitPullRequest,
  other: Wrench,
};

function StatusMark({ status }: { status: ActivityStep["status"] }) {
  if (status === "failed") return <X className="h-3 w-3" style={{ color: "#D96B6B" }} />;
  if (status === "blocked") return <AlertTriangle className="h-3 w-3" style={{ color: "#D4A557" }} />;
  return null;
}

function ItemRow({ item, onShowDiff }: { item: ActivityItem; onShowDiff?: (path?: string) => void }) {
  const duration = formatDuration(item.durationMs);
  const clickable = Boolean(item.path && onShowDiff && item.status === "ok");
  const text = (
    <span
      className={`min-w-0 truncate ${item.mono ? "font-mono text-[11.5px]" : "text-[12px]"}`}
      style={{ color: "var(--orion-text)" }}
      title={item.text}
    >
      {item.text}
    </span>
  );
  return (
    <li className="flex flex-col gap-0.5 py-0.5">
      <div className="flex min-w-0 items-center gap-2">
        {clickable ? (
          <button
            type="button"
            onClick={() => onShowDiff?.(item.path)}
            className="min-w-0 text-left cursor-pointer hover:underline"
            title="Show this file's changes"
          >
            {text}
          </button>
        ) : (
          text
        )}
        {typeof item.exitCode === "number" && (
          <span
            className="shrink-0 rounded px-1.5 py-0.5 font-mono text-[10.5px]"
            style={{
              backgroundColor: item.exitCode === 0 ? "rgba(76,175,116,0.15)" : "rgba(217,107,107,0.15)",
              color: item.exitCode === 0 ? "#4CAF74" : "#D96B6B",
            }}
          >
            exit {item.exitCode}
          </span>
        )}
        {item.status === "blocked" && (
          <span className="shrink-0 text-[10.5px]" style={{ color: "#D4A557" }}>
            blocked
          </span>
        )}
        {duration && (
          <span className="ml-auto shrink-0 text-[10.5px]" style={{ color: "var(--orion-text-secondary)" }}>
            {duration}
          </span>
        )}
      </div>
      {item.detail && (
        <div className="pl-0.5 text-[11.5px]" style={{ color: item.status === "ok" ? "var(--orion-text-secondary)" : "#D96B6B" }}>
          {item.detail}
        </div>
      )}
    </li>
  );
}

export function StepRow({ step, onShowDiff }: { step: ActivityStep; onShowDiff?: (path?: string) => void }) {
  const [open, setOpen] = useState(false);
  const Icon = KIND_ICON[step.kind];
  const duration = formatDuration(step.durationMs);
  return (
    <div>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="group flex w-full items-center gap-2 rounded-md py-1 text-left cursor-pointer focus:outline-none focus-visible:ring-2"
        style={{ color: "var(--orion-text-secondary)" }}
      >
        <Icon className="h-3.5 w-3.5 shrink-0 opacity-80" />
        <span className="min-w-0 truncate text-[12.5px] group-hover:text-[var(--orion-text)]">
          {step.title}
          {step.subtitle && <span className="opacity-70">{` · ${step.subtitle}`}</span>}
        </span>
        <StatusMark status={step.status} />
        {duration && step.durationMs >= 1000 && <span className="shrink-0 text-[10.5px] opacity-60">{duration}</span>}
        {open ? <ChevronDown className="h-3.5 w-3.5 shrink-0 opacity-60" /> : <ChevronRight className="h-3.5 w-3.5 shrink-0 opacity-60" />}
      </button>
      {open && (
        <ul
          className="mb-1 ml-1.5 mt-0.5 space-y-0.5 border-l pl-3.5 select-text"
          style={{ borderColor: "var(--orion-border)" }}
        >
          {step.items.map((item) => (
            <ItemRow key={item.key} item={item} onShowDiff={onShowDiff} />
          ))}
        </ul>
      )}
    </div>
  );
}

function AgentStepsInner({ message, onShowDiff }: AgentStepsProps) {
  const [showReasoning, setShowReasoning] = useState(false);
  const steps = buildActivitySteps(toolCallsOf(message));
  const worked = formatDuration(message.verification_json?.duration_ms);
  const testsStatus = message.verification_json?.tests_status;
  const reasoning = message.reasoning_content;
  const edited = editedPaths(steps);
  const showDiffButton = Boolean(onShowDiff) && hasWorkspaceEdits(steps);

  if (steps.length === 0 && !worked && !reasoning) return null;

  return (
    <div className="mb-3 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
      {(worked || testsStatus) && (
        <div className="mb-1 flex flex-wrap items-center gap-2 text-[12px]">
          {worked && <span className="font-medium">Worked for {worked}</span>}
          {testsStatus && (
            <span
              className="rounded px-1.5 py-0.5 font-mono text-[10.5px]"
              style={{
                backgroundColor:
                  testsStatus === "passed" ? "rgba(76,175,116,0.15)" : testsStatus === "failed" ? "rgba(217,107,107,0.15)" : "rgba(150,150,150,0.15)",
                color: testsStatus === "passed" ? "#4CAF74" : testsStatus === "failed" ? "#D96B6B" : "var(--orion-text-secondary)",
              }}
            >
              tests {testsStatus.replace("_", " ")}
            </span>
          )}
        </div>
      )}

      {steps.length > 0 && (
        <div className="space-y-0.5">
          {steps.map((step) => (
            <StepRow key={step.key} step={step} onShowDiff={onShowDiff} />
          ))}
        </div>
      )}

      {showDiffButton && (
        <button
          type="button"
          onClick={() => onShowDiff?.(edited[0])}
          className="mt-2 inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] font-medium cursor-pointer transition hover:bg-[var(--orion-surface-hover)]"
          style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)", color: "var(--orion-text)" }}
        >
          <GitCompare className="h-3.5 w-3.5" />
          Show git diff
          {edited.length > 0 && <span style={{ color: "var(--orion-text-secondary)" }}>{`· ${edited.length} ${edited.length === 1 ? "file" : "files"}`}</span>}
        </button>
      )}

      {reasoning && (
        <div className="mt-1.5">
          <button
            type="button"
            onClick={() => setShowReasoning((v) => !v)}
            aria-expanded={showReasoning}
            className="inline-flex items-center gap-1 text-[11.5px] cursor-pointer hover:text-[var(--orion-text)]"
          >
            {showReasoning ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
            Reasoning
          </button>
          {showReasoning && (
            <div
              className="mt-1 whitespace-pre-wrap rounded-lg border p-2.5 font-mono text-[11.5px] leading-relaxed select-text"
              style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
            >
              {reasoning}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** One malformed record must never take the conversation down with it. */
export function AgentSteps(props: AgentStepsProps) {
  return (
    <ErrorBoundary
      fallback={
        <div className="mb-3 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
          Activity details could not be shown for this reply.
        </div>
      }
    >
      <AgentStepsInner {...props} />
    </ErrorBoundary>
  );
}
