"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Database,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Terminal,
  XCircle,
} from "lucide-react";
import { api } from "../../lib/api-client";
import { getSupabaseAccessToken } from "../../lib/supabase";

interface AgentRow {
  id: string;
  name: string;
  agent_type: string;
  adapter_kind: string;
  capabilities: string[];
  connection_status: string;
  verified: boolean;
  availability: string;
  last_verified_at: string | null;
  last_error: string | null;
}

interface TaskRow {
  id: string;
  workspace_id: string;
  repo_id: string | null;
  title: string;
  description: string;
  status: string;
  assigned_agent_id: string | null;
  reviewer_agent_id: string | null;
  memory_context: Array<{ event_type?: string; agent_source?: string; summary?: string }>;
  proposed_changes_summary: string | null;
  consolidated_report: string | null;
  disagreement_detected: boolean;
  disagreement_summary: string | null;
  geniffy_synced_at: string | null;
  retry_count: number;
  created_by: string;
  updated_at: string | null;
}

interface ExecutionRow {
  id: string;
  task_id: string;
  agent_name: string;
  agent_type: string;
  role: string;
  status: string;
  raw_output: string;
  verdict: string | null;
  exit_code: number | null;
  duration_ms: number | null;
  error_message: string | null;
  created_at: string | null;
}

interface VerificationRow {
  id: string;
  task_id: string;
  command: string;
  status: "PASS" | "FAIL" | "NOT_RUN";
  exit_code: number | null;
  stdout: string;
  stderr: string;
  duration_ms: number | null;
  executed_at: string | null;
}

interface ApprovalRow {
  id: string;
  task_id: string;
  action_type: string;
  status: string;
  proposed_changes: string;
  verification_status: string;
  requested_by: string;
  decided_by: string | null;
  decision_note: string | null;
  created_at: string | null;
}

interface TimelineEvent {
  kind: string;
  id: string;
  task_id: string;
  title: string;
  status: string;
  verdict: string | null;
  timestamp: string | null;
}

function statusColor(status: string): string {
  switch (status.toLowerCase()) {
    case "connected":
    case "completed":
    case "pass":
    case "approved":
      return "#4CAF74";
    case "running":
    case "assigned":
    case "pending":
    case "awaiting_approval":
    case "available_unverified":
      return "#D4A557";
    case "failed":
    case "disconnected":
    case "fail":
    case "rejected":
    case "block":
      return "#D96B6B";
    default:
      return "var(--orion-text-secondary)";
  }
}

function Badge({ text, color }: { text: string; color?: string }) {
  const c = color || statusColor(text);
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium whitespace-nowrap"
      style={{
        color: c,
        backgroundColor: `color-mix(in srgb, ${c} 14%, transparent)`,
        border: `1px solid color-mix(in srgb, ${c} 32%, transparent)`,
      }}
    >
      {text}
    </span>
  );
}

async function cpFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const base = (api.baseUrl || "").replace(/\/+$/, "");
  const headers = new Headers(init?.headers || {});
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!headers.has("Authorization")) {
    const sbToken = getSupabaseAccessToken();
    const desktopToken =
      typeof localStorage !== "undefined"
        ? localStorage.getItem("orion_desktop_session_token")
        : null;
    const bearer = sbToken || desktopToken;
    if (bearer) {
      headers.set("Authorization", `Bearer ${bearer}`);
    }
  }
  const method = (init?.method || "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    let csrfToken: string | null = null;
    if (typeof document !== "undefined") {
      const match = document.cookie.match(/(?:^|;\s*)orion_csrf=([^;]+)/);
      if (match) {
        csrfToken = decodeURIComponent(match[1]);
      }
    }
    if (!csrfToken && typeof localStorage !== "undefined") {
      csrfToken = localStorage.getItem("orion_csrf_token");
    }
    if (csrfToken) {
      headers.set("X-CSRF-Token", csrfToken);
    }
  }
  const res = await fetch(`${base}/api/v1/control-plane${path}`, {
    ...init,
    credentials: "include",
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(text || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export function AgentControlCenter() {
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [tasks, setTasks] = useState<TaskRow[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRow[]>([]);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);

  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [executions, setExecutions] = useState<ExecutionRow[]>([]);
  const [verifications, setVerifications] = useState<VerificationRow[]>([]);
  const [taskApprovals, setTaskApprovals] = useState<ApprovalRow[]>([]);

  const [newTitle, setNewTitle] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [investigatorId, setInvestigatorId] = useState("");
  const [reviewerId, setReviewerId] = useState("");
  const [verifyCommand, setVerifyCommand] = useState("pytest tests/unit/test_memory_service.py -q");
  const [approvalNote, setApprovalNote] = useState("");

  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [aRes, tRes, apRes, tlRes] = await Promise.all([
        cpFetch<{ agents: AgentRow[] }>("/agents"),
        cpFetch<{ tasks: TaskRow[] }>("/tasks"),
        cpFetch<{ approvals: ApprovalRow[] }>("/approvals"),
        cpFetch<{ events: TimelineEvent[] }>("/timeline"),
      ]);
      setAgents(aRes.agents || []);
      setTasks(tRes.tasks || []);
      setApprovals(apRes.approvals || []);
      setTimeline(tlRes.events || []);

      if (!investigatorId && aRes.agents.length > 0) {
        const connected = aRes.agents.filter((a) => a.verified);
        setInvestigatorId((connected[0] || aRes.agents[0]).id);
        setReviewerId((connected[1] || aRes.agents[1] || aRes.agents[0]).id);
      }
      if (!selectedTaskId && tRes.tasks.length > 0) {
        setSelectedTaskId(tRes.tasks[0].id);
      }
    } catch (err) {
      setMessage({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to load Control Center data",
      });
    }
  }, [investigatorId, selectedTaskId]);

  const loadTaskDetail = useCallback(async (taskId: string) => {
    try {
      const detail = await cpFetch<{
        task: TaskRow;
        executions: ExecutionRow[];
        verifications: VerificationRow[];
        approvals: ApprovalRow[];
      }>(`/tasks/${taskId}`);
      setExecutions(detail.executions || []);
      setVerifications(detail.verifications || []);
      setTaskApprovals(detail.approvals || []);
    } catch {
      setExecutions([]);
      setVerifications([]);
      setTaskApprovals([]);
    }
  }, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void loadAll();
    }, 0);
    return () => window.clearTimeout(t);
  }, [loadAll]);

  useEffect(() => {
    if (!selectedTaskId) return;
    const t = window.setTimeout(() => {
      void loadTaskDetail(selectedTaskId);
    }, 0);
    return () => window.clearTimeout(t);
  }, [selectedTaskId, loadTaskDetail]);

  const selectedTask = tasks.find((t) => t.id === selectedTaskId) || null;
  const latestInv = [...executions].reverse().find((e) => e.role === "investigator");
  const latestRev = [...executions].reverse().find((e) => e.role === "reviewer");
  const effectiveInvestigatorId =
    investigatorId || (agents.find((a) => a.verified) || agents[0])?.id || "";
  const effectiveReviewerId =
    reviewerId ||
    agents.filter((a) => a.verified)[1]?.id ||
    agents[1]?.id ||
    agents[0]?.id ||
    "";

  const runAction = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    setMessage(null);
    try {
      await fn();
      await loadAll();
      if (selectedTaskId) await loadTaskDetail(selectedTaskId);
    } catch (err) {
      setMessage({
        ok: false,
        text: err instanceof Error ? err.message : `${label} failed`,
      });
    } finally {
      setBusy(null);
    }
  };

  const handleDiscover = () =>
    runAction("discover", async () => {
      await cpFetch("/agents/discover", { method: "POST" });
      setMessage({ ok: true, text: "Scanned host and refreshed agent verification status." });
    });

  const handleVerifyAgent = (agentId: string) =>
    runAction(`verify-${agentId}`, async () => {
      const updated = await cpFetch<AgentRow>(`/agents/${agentId}/verify`, { method: "POST" });
      setMessage({
        ok: updated.verified,
        text: `${updated.name}: ${updated.connection_status}${updated.last_error ? ` — ${updated.last_error}` : ""}`,
      });
    });

  const handleCreateTask = () => {
    if (!newTitle.trim() || !newDescription.trim()) return;
    void runAction("create", async () => {
      const created = await cpFetch<TaskRow>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          title: newTitle.trim(),
          description: newDescription.trim(),
        }),
      });
      setNewTitle("");
      setNewDescription("");
      setSelectedTaskId(created.id);
      setMessage({
        ok: true,
        text: `Created task "${created.title}" with ${created.memory_context.length} Geniffy context item(s).`,
      });
    });
  };

  const handleInvestigate = () => {
    if (!selectedTask || !effectiveInvestigatorId) {
      setMessage({ ok: false, text: "Select a task and investigator agent first." });
      return;
    }
    const agentName = agents.find((a) => a.id === effectiveInvestigatorId)?.name || "agent";
    void runAction("investigate", async () => {
      setMessage({ ok: true, text: `Running investigation with ${agentName}...` });
      await cpFetch(`/tasks/${selectedTask.id}/investigate`, {
        method: "POST",
        body: JSON.stringify({ agent_id: effectiveInvestigatorId }),
      });
      setMessage({ ok: true, text: `Investigation completed (${agentName}).` });
    });
  };

  const handleReview = () => {
    if (!selectedTask || !effectiveReviewerId) {
      setMessage({ ok: false, text: "Select a task and reviewer agent first." });
      return;
    }
    const agentName = agents.find((a) => a.id === effectiveReviewerId)?.name || "agent";
    void runAction("review", async () => {
      setMessage({ ok: true, text: `Running independent review with ${agentName}...` });
      await cpFetch(`/tasks/${selectedTask.id}/review`, {
        method: "POST",
        body: JSON.stringify({ agent_id: effectiveReviewerId }),
      });
      setMessage({ ok: true, text: `Independent review completed and compared (${agentName}).` });
    });
  };

  const handleVerifyTask = () => {
    if (!selectedTask || !verifyCommand.trim()) return;
    void runAction("verify-task", async () => {
      const res = await cpFetch<{ verification: VerificationRow }>(`/tasks/${selectedTask.id}/verify`, {
        method: "POST",
        body: JSON.stringify({ command: verifyCommand.trim() }),
      });
      setMessage({
        ok: res.verification.status === "PASS",
        text: `Verification result: ${res.verification.status} (exit ${res.verification.exit_code ?? "n/a"})`,
      });
    });
  };

  const handleRetryTask = (taskId: string) =>
    runAction("retry", async () => {
      await cpFetch(`/tasks/${taskId}/retry`, { method: "POST" });
      setMessage({ ok: true, text: "Task reset to pending for retry." });
    });

  const handleRequestApproval = () => {
    if (!selectedTask) return;
    void runAction("request-approval", async () => {
      await cpFetch(`/tasks/${selectedTask.id}/approvals`, {
        method: "POST",
        body: JSON.stringify({
          action_type: "draft_pr",
          proposed_changes: approvalNote.trim() || selectedTask.title,
        }),
      });
      setApprovalNote("");
      setMessage({ ok: true, text: "Draft PR approval requested — waiting for developer decision." });
    });
  };

  const handleDecision = (approvalId: string, decision: "approved" | "rejected") =>
    runAction(`decide-${approvalId}`, async () => {
      await cpFetch(`/approvals/${approvalId}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      });
      setMessage({ ok: true, text: `Approval ${decision}.` });
    });

  const handleSyncMemory = () => {
    if (!selectedTask) return;
    void runAction("sync-memory", async () => {
      await cpFetch(`/tasks/${selectedTask.id}/sync-memory`, { method: "POST" });
      setMessage({ ok: true, text: "Engineering history queued for Geniffy Project Space." });
    });
  };

  return (
    <div
      className="h-full w-full overflow-y-auto px-6 py-6"
      style={{ backgroundColor: "var(--orion-bg)", color: "var(--orion-text)" }}
    >
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Agent Control Center</h1>
            <p className="text-sm" style={{ color: "var(--orion-text-secondary)" }}>
              Coordinate coding agents, verify proposed fixes independently, and gate changes with human approval.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void loadAll()}
              className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void handleDiscover()}
              disabled={busy !== null}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold text-black cursor-pointer disabled:opacity-60"
              style={{ backgroundColor: "var(--orion-accent, #7ED957)" }}
            >
              <Bot className="h-3.5 w-3.5" />
              Discover &amp; Verify Agents
            </button>
          </div>
        </div>

        {message && (
          <div
            className="rounded-xl border px-4 py-2.5 text-xs"
            style={{
              borderColor: message.ok ? "rgba(76,175,116,0.4)" : "rgba(217,107,107,0.4)",
              backgroundColor: message.ok ? "rgba(76,175,116,0.10)" : "rgba(217,107,107,0.10)",
              color: message.ok ? "#4CAF74" : "#D96B6B",
            }}
          >
            {message.text}
          </div>
        )}

        {/* 1. Registered Agents & Connection Status */}
        <section
          className="rounded-2xl border p-4"
          style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
        >
          <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
            <Bot className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
            Registered Agents ({agents.length})
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
            {agents.map((a) => (
              <div
                key={a.id}
                className="rounded-xl border p-3"
                style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold">{a.name}</div>
                    <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                      type: {a.agent_type} · {a.adapter_kind}
                    </div>
                  </div>
                  <Badge text={a.verified ? "connected" : a.connection_status} />
                </div>
                <div className="mt-2 flex flex-wrap gap-1">
                  {a.capabilities.map((cap) => (
                    <span
                      key={cap}
                      className="rounded px-1.5 py-0.5 text-[10px]"
                      style={{ backgroundColor: "var(--orion-surface)", color: "var(--orion-text-secondary)" }}
                    >
                      {cap}
                    </span>
                  ))}
                </div>
                {a.last_error && (
                  <p className="mt-2 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                    {a.last_error}
                  </p>
                )}
                <button
                  type="button"
                  onClick={() => void handleVerifyAgent(a.id)}
                  disabled={busy !== null}
                  className="mt-2.5 rounded-md border px-2.5 py-1 text-[11px] font-medium cursor-pointer"
                  style={{ borderColor: "var(--orion-border)" }}
                >
                  Verify Connection
                </button>
              </div>
            ))}
          </div>
        </section>

        {/* 2. Create Task + Active Engineering Tasks */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
          <section
            className="rounded-2xl border p-4 lg:col-span-2"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
          >
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <Plus className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
              Create Engineering Task
            </div>
            <div className="space-y-2.5">
              <input
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                placeholder="Task title (e.g. Audit billing mypy errors)"
                className="w-full rounded-lg border px-3 py-2 text-xs focus:outline-none"
                style={{
                  borderColor: "var(--orion-border)",
                  backgroundColor: "var(--orion-input)",
                  color: "var(--orion-text)",
                }}
              />
              <textarea
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
                placeholder="Describe the engineering issue or verification goal..."
                rows={3}
                className="w-full rounded-lg border px-3 py-2 text-xs focus:outline-none"
                style={{
                  borderColor: "var(--orion-border)",
                  backgroundColor: "var(--orion-input)",
                  color: "var(--orion-text)",
                }}
              />
              <button
                type="button"
                onClick={handleCreateTask}
                disabled={busy !== null || !newTitle.trim() || !newDescription.trim()}
                className="w-full rounded-lg py-2 text-xs font-semibold text-black cursor-pointer disabled:opacity-50"
                style={{ backgroundColor: "var(--orion-accent, #7ED957)" }}
              >
                Create Task (Pulls Geniffy Context)
              </button>
            </div>

            <div className="mt-5 mb-2 text-xs font-semibold" style={{ color: "var(--orion-text-secondary)" }}>
              Active Engineering Tasks ({tasks.length})
            </div>
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {tasks.length === 0 ? (
                <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                  No engineering tasks yet. Create one above.
                </p>
              ) : (
                tasks.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setSelectedTaskId(t.id)}
                    className="w-full rounded-xl border p-2.5 text-left cursor-pointer"
                    style={{
                      borderColor:
                        t.id === selectedTaskId ? "var(--orion-accent)" : "var(--orion-border)",
                      backgroundColor: "var(--orion-bg)",
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-xs font-semibold">{t.title}</span>
                      <Badge text={t.status} />
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                      <span>Retries: {t.retry_count}</span>
                      {t.disagreement_detected && (
                        <span className="text-[#D4A557] font-medium">Disagreement flagged</span>
                      )}
                    </div>
                  </button>
                ))
              )}
            </div>
          </section>

          {/* 3. Selected Task Coordination, Comparison, Verification */}
          <section
            className="rounded-2xl border p-4 lg:col-span-3 space-y-4"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
          >
            {!selectedTask ? (
              <p className="text-sm" style={{ color: "var(--orion-text-secondary)" }}>
                Select or create an engineering task to assign agents, run verification, and review approvals.
              </p>
            ) : (
              <>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="text-base font-semibold">{selectedTask.title}</h2>
                    <p className="text-xs mt-0.5" style={{ color: "var(--orion-text-secondary)" }}>
                      {selectedTask.description}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge text={selectedTask.status} />
                    {selectedTask.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => void handleRetryTask(selectedTask.id)}
                        className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] cursor-pointer"
                        style={{ borderColor: "var(--orion-border)" }}
                      >
                        <RotateCcw className="h-3 w-3" /> Retry
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={handleSyncMemory}
                      disabled={busy !== null}
                      className="inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] cursor-pointer"
                      style={{ borderColor: "var(--orion-border)" }}
                    >
                      <Database className="h-3 w-3" /> Save to Geniffy
                    </button>
                  </div>
                </div>

                {selectedTask.disagreement_detected && (
                  <div
                    className="flex items-start gap-2 rounded-xl border p-3 text-xs"
                    style={{
                      borderColor: "rgba(212,165,87,0.45)",
                      backgroundColor: "rgba(212,165,87,0.12)",
                      color: "#D4A557",
                    }}
                  >
                    <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>{selectedTask.disagreement_summary || "Disagreement detected — human review required."}</span>
                  </div>
                )}

                {/* Task Assignment Controls */}
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <div className="space-y-1">
                    <label className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                      Investigator Agent
                    </label>
                    <div className="flex gap-1.5">
                      <select
                        value={investigatorId}
                        onChange={(e) => setInvestigatorId(e.target.value)}
                        className="flex-1 rounded-lg border px-2 py-1.5 text-xs"
                        style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
                      >
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} ({a.verified ? "verified" : a.connection_status})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={handleInvestigate}
                        disabled={busy !== null}
                        className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                        style={{ borderColor: "var(--orion-border)" }}
                      >
                        {busy === "investigate" ? (
                          <RefreshCw className="h-3 w-3 animate-spin" />
                        ) : (
                          <Play className="h-3 w-3" />
                        )}{" "}
                        {busy === "investigate" ? "Running..." : "Run"}
                      </button>
                    </div>
                  </div>
                  <div className="space-y-1">
                    <label className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                      Independent Reviewer Agent
                    </label>
                    <div className="flex gap-1.5">
                      <select
                        value={reviewerId}
                        onChange={(e) => setReviewerId(e.target.value)}
                        className="flex-1 rounded-lg border px-2 py-1.5 text-xs"
                        style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
                      >
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name} ({a.verified ? "verified" : a.connection_status})
                          </option>
                        ))}
                      </select>
                      <button
                        type="button"
                        onClick={handleReview}
                        disabled={busy !== null}
                        className="inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                        style={{ borderColor: "var(--orion-border)" }}
                      >
                        {busy === "review" ? (
                          <RefreshCw className="h-3 w-3 animate-spin" />
                        ) : (
                          <ShieldAlert className="h-3 w-3" />
                        )}{" "}
                        {busy === "review" ? "Reviewing..." : "Review"}
                      </button>
                    </div>
                  </div>
                </div>

                {/* Agent Comparison */}
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div
                    className="rounded-xl border p-3"
                    style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                  >
                    <div className="mb-1 flex items-center justify-between text-xs font-semibold">
                      <span>Investigator: {latestInv?.agent_name || "Unassigned"}</span>
                      {latestInv && <Badge text={latestInv.status} />}
                    </div>
                    <pre className="max-h-36 overflow-auto whitespace-pre-wrap text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                      {latestInv?.raw_output || latestInv?.error_message || "No investigation run yet."}
                    </pre>
                  </div>
                  <div
                    className="rounded-xl border p-3"
                    style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                  >
                    <div className="mb-1 flex items-center justify-between text-xs font-semibold">
                      <span>Reviewer: {latestRev?.agent_name || "Unassigned"}</span>
                      {latestRev && <Badge text={latestRev.verdict || latestRev.status} />}
                    </div>
                    <pre className="max-h-36 overflow-auto whitespace-pre-wrap text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                      {latestRev?.raw_output || latestRev?.error_message || "No independent review yet."}
                    </pre>
                  </div>
                </div>

                {/* Independent Verification */}
                <div
                  className="rounded-xl border p-3 space-y-2"
                  style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                >
                  <div className="flex items-center gap-2 text-xs font-semibold">
                    <Terminal className="h-3.5 w-3.5" style={{ color: "var(--orion-accent)" }} />
                    Independent Verification (PASS / FAIL / NOT_RUN)
                  </div>
                  <div className="flex gap-2">
                    <input
                      value={verifyCommand}
                      onChange={(e) => setVerifyCommand(e.target.value)}
                      className="flex-1 rounded-lg border px-2.5 py-1.5 font-mono text-[11px]"
                      style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
                    />
                    <button
                      type="button"
                      onClick={handleVerifyTask}
                      disabled={busy !== null}
                      className="rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                      style={{ borderColor: "var(--orion-border)" }}
                    >
                      Run Test
                    </button>
                  </div>
                  {verifications.length === 0 ? (
                    <Badge text="NOT_RUN" />
                  ) : (
                    verifications.slice(0, 3).map((v) => (
                      <div key={v.id} className="rounded-lg border p-2 text-[11px]" style={{ borderColor: "var(--orion-border)" }}>
                        <div className="flex items-center justify-between gap-2">
                          <code className="truncate">{v.command}</code>
                          <Badge text={`${v.status} (exit ${v.exit_code ?? "n/a"})`} color={statusColor(v.status)} />
                        </div>
                        {(v.stdout || v.stderr) && (
                          <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[10px]" style={{ color: "var(--orion-text-secondary)" }}>
                            {(v.stdout || v.stderr).slice(0, 800)}
                          </pre>
                        )}
                      </div>
                    ))
                  )}
                </div>

                {/* Request Draft PR Approval */}
                <div className="flex gap-2">
                  <input
                    value={approvalNote}
                    onChange={(e) => setApprovalNote(e.target.value)}
                    placeholder="Proposed changes summary for Draft PR approval..."
                    className="flex-1 rounded-lg border px-2.5 py-1.5 text-xs"
                    style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-input)" }}
                  />
                  <button
                    type="button"
                    onClick={handleRequestApproval}
                    disabled={busy !== null}
                    className="inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer"
                    style={{ borderColor: "var(--orion-border)" }}
                  >
                    <ClipboardCheck className="h-3.5 w-3.5" /> Request Approval
                  </button>
                </div>
                {taskApprovals.length > 0 && (
                  <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                    Latest approval: <Badge text={taskApprovals[0].status} /> (verification: {taskApprovals[0].verification_status})
                  </div>
                )}
              </>
            )}
          </section>
        </div>

        {/* 4. Approval Queue + Agent Activity Timeline */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section
            className="rounded-2xl border p-4"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
          >
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <ClipboardCheck className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
              Approval Queue ({approvals.length})
            </div>
            {approvals.length === 0 ? (
              <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                No approvals requested yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                {approvals.map((ap) => (
                  <div
                    key={ap.id}
                    className="rounded-xl border p-3"
                    style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold uppercase">{ap.action_type}</span>
                      <div className="flex items-center gap-1.5">
                        <Badge text={`tests: ${ap.verification_status}`} color={statusColor(ap.verification_status)} />
                        <Badge text={ap.status} />
                      </div>
                    </div>
                    <p className="mt-1 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                      {ap.proposed_changes}
                    </p>
                    {ap.status === "pending" && (
                      <div className="mt-2.5 flex gap-2">
                        <button
                          type="button"
                          onClick={() => void handleDecision(ap.id, "approved")}
                          className="inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold text-black cursor-pointer"
                          style={{ backgroundColor: "#4CAF74" }}
                        >
                          <CheckCircle2 className="h-3 w-3" /> Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDecision(ap.id, "rejected")}
                          className="inline-flex items-center gap-1 rounded-md border px-2.5 py-1 text-[11px] font-medium text-[#D96B6B] cursor-pointer"
                          style={{ borderColor: "rgba(217,107,107,0.4)" }}
                        >
                          <XCircle className="h-3 w-3" /> Reject
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section
            className="rounded-2xl border p-4"
            style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-surface)" }}
          >
            <div className="mb-3 flex items-center gap-2 text-sm font-semibold">
              <Activity className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
              Agent Activity Timeline
            </div>
            {timeline.length === 0 ? (
              <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                No agent executions or verification runs yet.
              </p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {timeline.map((ev) => (
                  <div
                    key={`${ev.kind}-${ev.id}`}
                    className="flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs"
                    style={{ borderColor: "var(--orion-border)", backgroundColor: "var(--orion-bg)" }}
                  >
                    <span className="truncate">{ev.title}</span>
                    <Badge text={ev.status} />
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
