"use client";

import { useEffect, useId, useState } from "react";
import {
  CalendarDays,
  CircleStop,
  Clock,
  Loader2,
  Play,
  X,
} from "lucide-react";
import { api } from "../../lib/api-client";

type Schedule = {
  id: string;
  session_id: string;
  prompt: string;
  repeat: string;
  time_of_day: string;
  timezone: string;
  automation_scope?: string[];
  min_severity?: string;
  ends_at: string | null;
  max_runs: number | null;
  runs_count: number;
  status: string;
  next_run_at: string | null;
  last_run_at: string | null;
  last_error: string | null;
};

type RepeatChoice = "daily" | "weekdays" | "weekly" | "monthly" | "on_push";
type ScopeChoice =
  | "all"
  | "ci_cd"
  | "bugs"
  | "secrets"
  | "security_vulnerabilities"
  | "dependencies";
type SeverityChoice = "low" | "medium" | "high" | "critical";
type EndsChoice = "never" | "on_date" | "after_runs";

type AutomationSettings = {
  prompt: string;
  repeat: RepeatChoice;
  time: string;
  timezone: string;
  automation_scope: ScopeChoice[];
  min_severity: SeverityChoice;
  ends: EndsChoice;
  ends_at: string | null;
  max_runs: number | null;
};

const REPEAT_OPTIONS: ReadonlyArray<{ value: RepeatChoice; label: string }> = [
  { value: "daily", label: "Daily" },
  { value: "weekdays", label: "Weekdays" },
  { value: "weekly", label: "Weekly" },
  { value: "monthly", label: "Monthly" },
  { value: "on_push", label: "On push" },
];

const SCOPE_OPTIONS: ReadonlyArray<{ value: ScopeChoice; label: string }> = [
  { value: "all", label: "All" },
  { value: "ci_cd", label: "CI/CD" },
  { value: "bugs", label: "Bugs" },
  { value: "secrets", label: "Secrets" },
  { value: "security_vulnerabilities", label: "Security vulnerabilities" },
  { value: "dependencies", label: "Dependencies" },
];

const SEVERITY_OPTIONS: ReadonlyArray<{ value: SeverityChoice; label: string }> = [
  { value: "low", label: "Low" },
  { value: "medium", label: "Medium" },
  { value: "high", label: "High" },
  { value: "critical", label: "Critical" },
];

const ENDS_OPTIONS: ReadonlyArray<{ value: EndsChoice; label: string }> = [
  { value: "never", label: "Never" },
  { value: "on_date", label: "On a date" },
  { value: "after_runs", label: "After runs" },
];

function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function parseUtcDate(value: string | null | undefined): Date | null {
  if (!value) return null;
  const hasZone = /(?:[zZ]|[+-]\d{2}:\d{2})$/.test(value);
  const date = new Date(hasZone ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

function localDateInput(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function defaultEndDate(): string {
  const date = new Date();
  date.setDate(date.getDate() + 7);
  return localDateInput(date);
}

function localEndOfDayToUtcIso(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(`${value}T23:59:59.999`);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

function isRepeatChoice(value: string): value is RepeatChoice {
  return REPEAT_OPTIONS.some((option) => option.value === value);
}

function isScopeChoice(value: string): value is ScopeChoice {
  return SCOPE_OPTIONS.some((option) => option.value === value);
}

function isSeverityChoice(value: string): value is SeverityChoice {
  return SEVERITY_OPTIONS.some((option) => option.value === value);
}

function initialScope(schedule: Schedule | null): ScopeChoice[] {
  const picked = (schedule?.automation_scope ?? []).filter(isScopeChoice);
  if (picked.length === 0 || picked.includes("all")) return ["all"];
  return Array.from(new Set(picked));
}

function initialSeverity(schedule: Schedule | null): SeverityChoice {
  return schedule && schedule.min_severity && isSeverityChoice(schedule.min_severity)
    ? schedule.min_severity
    : "low";
}

function initialEnds(schedule: Schedule | null): EndsChoice {
  if (schedule?.ends_at) return "on_date";
  if (schedule?.max_runs != null) return "after_runs";
  return "never";
}

function ScheduleEditor({
  schedule,
  repoId,
  defaultPrompt,
  onClose,
  onSave,
  onStop,
}: {
  schedule: Schedule | null;
  repoId: string | null;
  defaultPrompt: string;
  onClose: () => void;
  onSave: (settings: AutomationSettings) => Promise<void>;
  onStop: () => Promise<void>;
}) {
  const fieldId = useId();
  const active = schedule?.status === "active";
  const timezone = typeof window !== "undefined" ? browserTimezone() : "your local timezone";
  const [repeat, setRepeat] = useState<RepeatChoice>(() =>
    schedule && isRepeatChoice(schedule.repeat) ? schedule.repeat : "daily"
  );
  const [time, setTime] = useState(() => schedule?.time_of_day || "09:00");
  const [scope, setScope] = useState<ScopeChoice[]>(() => initialScope(schedule));
  const [severity, setSeverity] = useState<SeverityChoice>(() => initialSeverity(schedule));
  const [ends, setEnds] = useState<EndsChoice>(() => initialEnds(schedule));
  const [endsAt, setEndsAt] = useState(() => {
    const savedEnd = parseUtcDate(schedule?.ends_at);
    return savedEnd ? localDateInput(savedEnd) : defaultEndDate();
  });
  const [maxRuns, setMaxRuns] = useState(() => schedule?.max_runs ?? 5);
  const [saving, setSaving] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggleScope = (choice: ScopeChoice) => {
    setScope((previous) => {
      if (choice === "all") return ["all"];
      const withoutAll = previous.filter((item) => item !== "all");
      if (withoutAll.includes(choice)) {
        const remaining = withoutAll.filter((item) => item !== choice);
        return remaining.length > 0 ? remaining : ["all"];
      }
      return [...withoutAll, choice];
    });
  };

  const save = async () => {
    if (saving || stopping) return;
    const promptToRepeat = (active ? schedule?.prompt : defaultPrompt).trim();
    if (!promptToRepeat) {
      setError("Send a message in this chat first, then set an automation timer.");
      return;
    }
    if (repeat === "on_push" && !repoId) {
      setError("Attach a repository to this chat before using On push.");
      return;
    }
    if (repeat !== "on_push" && !/^\d{2}:\d{2}$/.test(time)) {
      setError("Pick a time for the timer.");
      return;
    }
    let endsAtIso: string | null = null;
    if (ends === "on_date") {
      endsAtIso = localEndOfDayToUtcIso(endsAt);
      if (!endsAtIso || new Date(endsAtIso).getTime() <= Date.now()) {
        setError("Pick an end date in the future.");
        return;
      }
    }
    const normalizedMaxRuns =
      ends === "after_runs" ? Math.min(500, Math.max(1, Math.round(maxRuns))) : null;
    if (ends === "after_runs" && (!Number.isFinite(normalizedMaxRuns) || !normalizedMaxRuns)) {
      setError("Pick how many runs the automation should do.");
      return;
    }

    setSaving(true);
    setError(null);
    try {
      await onSave({
        prompt: promptToRepeat,
        repeat,
        time,
        timezone: browserTimezone(),
        automation_scope: scope,
        min_severity: severity,
        ends,
        ends_at: endsAtIso,
        max_runs: normalizedMaxRuns,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save the automation timer.");
    } finally {
      setSaving(false);
    }
  };

  const stop = async () => {
    if (saving || stopping) return;
    setStopping(true);
    setError(null);
    try {
      await onStop();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not stop the automation timer.");
    } finally {
      setStopping(false);
    }
  };

  const today = localDateInput(new Date());

  return (
    <section
      aria-label="Automation timer settings"
      className="w-full overflow-hidden rounded-2xl border shadow-2xl"
      style={{
        backgroundColor: "var(--orion-surface)",
        borderColor: "var(--orion-border)",
        color: "var(--orion-text)",
      }}
    >
      <div className="flex items-start justify-between gap-3 px-4 pt-4 pb-3">
        <div className="flex min-w-0 items-start gap-2">
          <Clock
            className="mt-0.5 h-4 w-4 shrink-0"
            style={{ color: "var(--orion-accent)" }}
          />
          <div className="min-w-0">
            <h3 className="text-[13px] font-semibold leading-5">
              {active ? "Edit automation" : "Automation timer"}
            </h3>
            <p
              className="text-[11px] leading-4"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              {active
                ? "Change what ORION automates or when it runs."
                : "Choose what to automate and when ORION repeats it."}
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close automation timer"
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
          style={{ color: "var(--orion-text-secondary)" }}
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="space-y-3 px-4">
        <div>
          <div
            className="mb-1.5 text-left text-[11.5px] font-medium"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            What to automate
          </div>
          <div
            role="group"
            aria-label="What to automate"
            className="flex flex-wrap gap-1.5"
          >
            {SCOPE_OPTIONS.map((option) => {
              const selected = scope.includes(option.value);
              return (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleScope(option.value)}
                  disabled={saving || stopping}
                  className="rounded-full border px-2.5 py-1 text-[11.5px] font-medium transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{
                    backgroundColor: selected
                      ? "color-mix(in srgb, var(--orion-accent) 16%, var(--orion-input))"
                      : "var(--orion-input)",
                    borderColor: selected ? "var(--orion-accent)" : "var(--orion-border)",
                    color: selected ? "var(--orion-accent)" : "var(--orion-text-secondary)",
                  }}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <div
            className="mb-1.5 text-left text-[11.5px] font-medium"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            Minimum severity
          </div>
          <div
            role="group"
            aria-label="Minimum severity"
            className="grid grid-cols-4 gap-1 rounded-full border p-1"
            style={{
              backgroundColor: "var(--orion-input)",
              borderColor: "var(--orion-border)",
            }}
          >
            {SEVERITY_OPTIONS.map((option) => {
              const selected = severity === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setSeverity(option.value)}
                  disabled={saving || stopping}
                  className="rounded-full px-2 py-1 text-[11.5px] font-medium transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{
                    backgroundColor: selected ? "var(--orion-accent)" : "transparent",
                    color: selected
                      ? "var(--orion-accent-foreground)"
                      : "var(--orion-text-secondary)",
                  }}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>

        <div
          className="overflow-hidden rounded-xl border"
          style={{
            backgroundColor: "var(--orion-input)",
            borderColor: "var(--orion-border)",
          }}
        >
          <div className="px-3 py-2.5">
            <div
              className="mb-1.5 text-left text-[11.5px] font-medium"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              Repeat
            </div>
            <div
              role="group"
              aria-label="Repeat frequency"
              className="flex flex-wrap gap-1.5"
            >
              {REPEAT_OPTIONS.map((option) => {
                const selected = repeat === option.value;
                const unavailable = option.value === "on_push" && !repoId;
                return (
                  <button
                    key={option.value}
                    type="button"
                    aria-pressed={selected}
                    disabled={saving || stopping || unavailable}
                    title={
                      unavailable
                        ? "Attach a repository to this chat to use On push."
                        : undefined
                    }
                    onClick={() => setRepeat(option.value)}
                    className="rounded-lg border px-2.5 py-1.5 text-[11.5px] font-medium transition cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                    style={{
                      backgroundColor: selected
                        ? "color-mix(in srgb, var(--orion-accent) 16%, var(--orion-surface))"
                        : "var(--orion-surface)",
                      borderColor: selected ? "var(--orion-accent)" : "var(--orion-border)",
                      color: selected
                        ? "var(--orion-accent)"
                        : "var(--orion-text-secondary)",
                    }}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
            {!repoId && (
              <p
                className="mt-1.5 text-left text-[10.5px] leading-4"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Attach a repository to this chat to use On push.
              </p>
            )}
          </div>

          {repeat !== "on_push" && (
            <div
              className="grid grid-cols-[84px_minmax(0,1fr)] items-center gap-2 border-t px-3 py-2"
              style={{ borderColor: "var(--orion-border)" }}
            >
              <label
                htmlFor={`${fieldId}-time`}
                className="text-left text-[11.5px]"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Time
              </label>
              <input
                id={`${fieldId}-time`}
                type="time"
                value={time}
                onChange={(event) => setTime(event.target.value)}
                disabled={saving || stopping}
                aria-label="Time of day"
                className="w-full rounded-md bg-transparent py-1 text-left font-mono text-[12px] font-medium outline-none disabled:opacity-60"
                style={{ color: "var(--orion-text)" }}
              />
            </div>
          )}

          <div
            className="border-t px-3 py-2.5"
            style={{ borderColor: "var(--orion-border)" }}
          >
            <div
              className="mb-1.5 text-left text-[11.5px] font-medium"
              style={{ color: "var(--orion-text-secondary)" }}
            >
              Ends
            </div>
            <div
              role="group"
              aria-label="When the automation ends"
              className="flex flex-wrap gap-1.5"
            >
              {ENDS_OPTIONS.map((option) => {
                const selected = ends === option.value;
                return (
                  <button
                    key={option.value}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => setEnds(option.value)}
                    disabled={saving || stopping}
                    className="rounded-lg border px-2.5 py-1.5 text-[11.5px] font-medium transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                    style={{
                      backgroundColor: selected
                        ? "color-mix(in srgb, var(--orion-accent) 16%, var(--orion-surface))"
                        : "var(--orion-surface)",
                      borderColor: selected ? "var(--orion-accent)" : "var(--orion-border)",
                      color: selected
                        ? "var(--orion-accent)"
                        : "var(--orion-text-secondary)",
                    }}
                  >
                    {option.label}
                  </button>
                );
              })}
            </div>
          </div>

          {ends === "on_date" && (
            <div
              className="grid grid-cols-[84px_minmax(0,1fr)] items-center gap-2 border-t px-3 py-2"
              style={{ borderColor: "var(--orion-border)" }}
            >
              <label
                htmlFor={`${fieldId}-ends-date`}
                className="inline-flex items-center gap-1.5 text-left text-[11.5px]"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                <CalendarDays className="h-3.5 w-3.5 shrink-0" />
                End date
              </label>
              <input
                id={`${fieldId}-ends-date`}
                type="date"
                min={today}
                value={endsAt}
                onChange={(event) => setEndsAt(event.target.value)}
                disabled={saving || stopping}
                className="w-full rounded-md bg-transparent py-1 text-left font-mono text-[11.5px] outline-none disabled:opacity-60"
                style={{ color: "var(--orion-text)" }}
              />
            </div>
          )}

          {ends === "after_runs" && (
            <div
              className="grid grid-cols-[84px_minmax(0,1fr)] items-center gap-2 border-t px-3 py-2"
              style={{ borderColor: "var(--orion-border)" }}
            >
              <label
                htmlFor={`${fieldId}-max-runs`}
                className="text-left text-[11.5px]"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Number of runs
              </label>
              <input
                id={`${fieldId}-max-runs`}
                type="number"
                min={1}
                max={500}
                value={maxRuns}
                onChange={(event) => setMaxRuns(Number(event.target.value))}
                disabled={saving || stopping}
                className="w-20 rounded-md bg-transparent py-1 text-left font-mono text-[12px] outline-none disabled:opacity-60"
                style={{ color: "var(--orion-text)" }}
              />
            </div>
          )}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="mx-4 mt-2 rounded-lg border border-[#5E2B2B] bg-[#2D1B1B] px-3 py-2 text-left text-[11.5px] text-[#D96B6B]"
        >
          {error}
        </div>
      )}

      <div className="flex flex-col gap-2 px-4 pt-3 pb-4">
        <p
          className="text-left text-[10.5px] leading-4"
          style={{ color: "var(--orion-text-secondary)" }}
        >
          {repeat === "on_push"
            ? "Runs when this chat's repository receives a push. This timer repeats the chat's latest task."
            : `Runs at this time in ${timezone}. This timer repeats the chat's latest task.`}
        </p>
        <div className="flex items-center justify-end gap-2">
          {active && (
            <button
              type="button"
              onClick={() => void stop()}
              disabled={stopping || saving}
              className="inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] font-medium transition hover:bg-[#D96B6B]/10 disabled:opacity-50 cursor-pointer"
              style={{ color: "#D96B6B" }}
            >
              {stopping ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <CircleStop className="h-3.5 w-3.5" />
              )}
              Stop
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            disabled={saving || stopping}
            className="rounded-full px-3 py-1.5 text-[12px] font-medium transition hover:bg-[var(--orion-surface-hover)] disabled:opacity-50 cursor-pointer"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving || stopping}
            className="inline-flex items-center gap-1.5 rounded-full px-4 py-1.5 text-[12px] font-medium transition disabled:opacity-60 cursor-pointer"
            style={{
              backgroundColor: "var(--orion-accent)",
              color: "var(--orion-accent-foreground)",
            }}
          >
            {saving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {saving ? "Saving..." : active ? "Update automation" : "Start automation"}
          </button>
        </div>
      </div>
    </section>
  );
}

export function ScheduleTaskPanel({
  sessionId,
  repoId = null,
  defaultPrompt,
  open,
  onOpenChange,
  onActiveChange,
}: {
  sessionId: string | null;
  repoId?: string | null;
  defaultPrompt: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onActiveChange?: (active: boolean) => void;
}) {
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [loadingSchedule, setLoadingSchedule] = useState(Boolean(sessionId));

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    (async () => {
      try {
        const data = (await api.getChatSchedule(sessionId)) as unknown as Schedule | null;
        if (!cancelled) {
          setSchedule(data);
          onActiveChange?.(data?.status === "active");
        }
      } catch {
        if (!cancelled) {
          setSchedule(null);
          onActiveChange?.(false);
        }
      } finally {
        if (!cancelled) setLoadingSchedule(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId, onActiveChange]);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onOpenChange(false);
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKey);
    };
  }, [open, onOpenChange]);

  const saveSchedule = async (settings: AutomationSettings) => {
    if (!sessionId) throw new Error("Open a chat before setting an automation timer.");
    const data = (await api.createChatSchedule(sessionId, settings)) as unknown as Schedule;
    setSchedule(data);
    onActiveChange?.(data.status === "active");
    onOpenChange(false);
  };

  const stopSchedule = async () => {
    if (!sessionId) return;
    await api.cancelChatSchedule(sessionId);
    setSchedule(null);
    onActiveChange?.(false);
    onOpenChange(false);
  };

  if (!open || !sessionId) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onOpenChange(false);
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Automation timer settings"
        className="max-h-[calc(100vh-2rem)] w-full max-w-[420px] overflow-y-auto"
      >
        {loadingSchedule ? (
          <section
            aria-label="Automation timer settings"
            className="flex w-full items-center gap-2 rounded-2xl border px-4 py-5 text-[12.5px] shadow-2xl"
            style={{
              backgroundColor: "var(--orion-surface)",
              borderColor: "var(--orion-border)",
              color: "var(--orion-text-secondary)",
            }}
          >
            <Loader2
              className="h-4 w-4 animate-spin"
              style={{ color: "var(--orion-accent)" }}
            />
            Loading timer settings...
          </section>
        ) : (
          <ScheduleEditor
            key={schedule?.id ?? "new-timer"}
            schedule={schedule}
            repoId={repoId}
            defaultPrompt={defaultPrompt}
            onClose={() => onOpenChange(false)}
            onSave={saveSchedule}
            onStop={stopSchedule}
          />
        )}
      </div>
    </div>
  );
}
