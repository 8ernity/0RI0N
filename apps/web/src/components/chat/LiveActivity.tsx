"use client";
import React, { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { buildActivitySteps, liveLabel } from "../../lib/activity";
import type { LiveCurrent } from "../../lib/activity";
import { api } from "../../lib/api-client";
import { ErrorBoundary } from "../common/ErrorBoundary";
import { StepRow } from "./AgentSteps";

interface LiveActivityProps {
  /** The conversation being worked on. Null until the first message has a conversation id. */
  sessionId: string | null;
  /** When this message was sent (ms since epoch). Steps of older runs are ignored. */
  startedAt: number | null;
  elapsedSeconds: number;
  /** Shown while the server has not reported anything yet. */
  fallbackLabel: string;
}

const POLL_MS = 900;
const CLOCK_SLACK_MS = 5000;

function Avatar() {
  return (
    <div
      className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border"
      style={{ backgroundColor: "var(--orion-surface)", borderColor: "var(--orion-border)" }}
    >
      <span className="inline-block h-2 w-2 rounded-full animate-ping" style={{ backgroundColor: "var(--orion-accent)" }} />
    </div>
  );
}

function LiveActivityInner({ sessionId, startedAt, elapsedSeconds, fallbackLabel }: LiveActivityProps) {
  const [calls, setCalls] = useState<unknown[]>([]);
  const [view, setView] = useState<{ phase: string; current: LiveCurrent | null }>({ phase: "", current: null });
  const received = useRef(0);

  useEffect(() => {
    if (!sessionId) return;
    let stopped = false;
    let timer: number | undefined;
    const tick = async () => {
      try {
        const snapshot = await api.getSessionActivity(sessionId, received.current);
        const current = startedAt === null || snapshot.started_at_ms >= startedAt - CLOCK_SLACK_MS;
        if (!stopped && snapshot.known && current) {
          if (snapshot.calls.length > 0) {
            received.current += snapshot.calls.length;
            setCalls((prev) => [...prev, ...snapshot.calls]);
          }
          setView({ phase: snapshot.phase, current: snapshot.current });
        }
      } catch {
        // A missed poll is harmless; the next one catches up.
      }
      if (!stopped) timer = window.setTimeout(() => void tick(), POLL_MS);
    };
    void tick();
    return () => {
      stopped = true;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [sessionId, startedAt]);

  const steps = buildActivitySteps(calls);
  const now = view.current ? liveLabel(view.current) : null;
  const label = now?.text ?? (view.phase || fallbackLabel);

  return (
    <div className="flex items-start gap-3.5 py-1 text-[13px]" aria-live="polite">
      <Avatar />
      <div className="min-w-0 flex-1 space-y-1 pt-0.5">
        <div className="flex items-center gap-2 font-medium" style={{ color: "var(--orion-text)" }}>
          <span className="animate-pulse">{steps.length > 0 ? "Working…" : "Thinking…"}</span>
          <span className="font-mono text-[11.5px] opacity-75" style={{ color: "var(--orion-text-secondary)" }}>
            {elapsedSeconds}s
          </span>
        </div>
        {steps.length > 0 && (
          <div className="space-y-0.5" style={{ color: "var(--orion-text-secondary)" }}>
            {steps.map((step) => (
              <StepRow key={step.key} step={step} />
            ))}
          </div>
        )}
        <div className="flex min-w-0 items-center gap-2 text-[12.5px]" style={{ color: "var(--orion-text-secondary)" }}>
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
          <span className="shrink-0">{label}</span>
          {now?.detail && (
            <span className="min-w-0 truncate font-mono text-[11.5px] opacity-80" title={now.detail}>
              {now.detail}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

/** Steps shown while a reply is being worked on. If anything about them breaks, the plain indicator remains. */
export function LiveActivity(props: LiveActivityProps) {
  return (
    <ErrorBoundary
      fallback={
        <div className="flex items-start gap-3.5 py-1 text-[13px]">
          <Avatar />
          <div className="space-y-1 pt-0.5">
            <div className="flex items-center gap-2 font-medium" style={{ color: "var(--orion-text)" }}>
              <span className="animate-pulse">Thinking…</span>
              <span className="font-mono text-[11.5px] opacity-75" style={{ color: "var(--orion-text-secondary)" }}>
                {props.elapsedSeconds}s
              </span>
            </div>
            <div className="text-[12px] opacity-80" style={{ color: "var(--orion-text-secondary)" }}>
              {props.fallbackLabel}
            </div>
          </div>
        </div>
      }
    >
      <LiveActivityInner {...props} />
    </ErrorBoundary>
  );
}
