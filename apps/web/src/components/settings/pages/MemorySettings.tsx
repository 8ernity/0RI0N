"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  Database,
  Download,
  Edit3,
  Eye,
  GitBranch,
  Loader2,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api } from "../../../lib/api-client";
import type {
  CrossAgentDemoResult,
  MemoryApprovalPolicy,
  MemoryAuditItem,
  MemoryDetailRecord,
  MemoryInspectResponse,
  MemoryScope,
  MemoryScopeConfig,
  MemorySkillsResponse,
  MemoryStatusResponse,
  MemorySyncEventItem,
  MemoryTimelineResponse,
  MemoryUsageResponse,
} from "../../../types/settings";
import { SettingsRow, SettingsSection, SettingsSwitch } from "../SettingsPrimitives";

interface RepoOption {
  id: string;
  full_name: string;
  workspace_id?: string;
}

const CONFIRM_STRINGS: Record<MemoryScope, string> = {
  user: "DELETE USER MEMORY",
  workspace: "DELETE WORKSPACE MEMORY",
  repository: "DELETE REPOSITORY MEMORY",
};

const SCOPE_LABELS: Record<MemoryScope, string> = {
  user: "User Memory",
  workspace: "Workspace Memory",
  repository: "Repository Memory",
};

function formatTime(value?: string | null): string {
  if (!value) return "Never";
  const dt = new Date(value);
  return Number.isNaN(dt.getTime()) ? value : dt.toLocaleString();
}

function formatAgentStatus(status: string): string {
  switch (status) {
    case "connected":
      return "Connected";
    case "user_action_required":
      return "User action required";
    case "blocked_by_external_configuration":
      return "Blocked externally";
    case "degraded":
      return "Degraded";
    case "disabled":
      return "Disabled";
    default:
      return status ? status.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()) : "Unknown";
  }
}

function formatAuditOperation(op: string, status: string): string {
  switch (op) {
    case "memory.briefing.retrieved":
      return "Briefing retrieved";
    case "memory.context.retrieved":
      return "Historical context retrieved";
    case "memory.retrieval.degraded":
      return "Retrieval degraded (Geniffy unavailable)";
    case "memory.handoff.queued":
      return "Structured handoff queued";
    case "memory.item.corrected":
      return "Memory correction completed";
    case "memory.item.deleted":
      return "Memory item forgotten";
    case "memory.item.fetched":
      return "Memory detail inspected";
    case "memory.ask":
      return "Grounded ask query run";
    case "memory.skills.matched":
      return "Repair skills matched";
    case "memory.skills.outcome":
      return "Skill verification outcome recorded";
    case "memory.skills.retired":
      return "Skill retired";
    case "memory.skills.restored":
      return "Skill restored";
    case "memory.intentions.resolved":
      return "Open intentions auto-completed";
    case "memory.intentions.updated":
      return "Intention status updated";
    case "memory.sync":
      return status === "succeeded" ? "Remote Geniffy sync confirmed" : "Synchronization failed";
    default:
      return op;
  }
}

export function MemorySettings({ highlightId }: { highlightId?: string | null }) {
  const [workspaceId, setWorkspaceId] = useState<string>("");
  const [repoId, setRepoId] = useState<string>("");
  const [repos, setRepos] = useState<RepoOption[]>([]);

  const [statusData, setStatusData] = useState<MemoryStatusResponse | null>(null);
  const [usageData, setUsageData] = useState<MemoryUsageResponse | null>(null);
  const [syncEvents, setSyncEvents] = useState<MemorySyncEventItem[]>([]);
  const [audits, setAudits] = useState<MemoryAuditItem[]>([]);

  const [activeScope, setActiveScope] = useState<MemoryScope>("repository");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [inspectData, setInspectData] = useState<MemoryInspectResponse | null>(null);
  const [inspectLoading, setInspectLoading] = useState(false);

  const [editingMemoryId, setEditingMemoryId] = useState<number | null>(null);
  const [editingText, setEditingText] = useState<string>("");

  const [deleteDialogScope, setDeleteDialogScope] = useState<MemoryScope | null>(null);
  const [deleteConfirmText, setDeleteConfirmText] = useState<string>("");

  const [detailModal, setDetailModal] = useState<MemoryDetailRecord | null>(null);
  const [askQuestion, setAskQuestion] = useState<string>("");
  const [askResult, setAskResult] = useState<{ answer: string; space_id: string } | null>(null);

  const [skillsData, setSkillsData] = useState<MemorySkillsResponse | null>(null);
  const [showRetiredSkills, setShowRetiredSkills] = useState<boolean>(false);
  const [timelineData, setTimelineData] = useState<MemoryTimelineResponse | null>(null);

  const [openPanels, setOpenPanels] = useState<{
    briefing: boolean;
    memories: boolean;
    timeline: boolean;
    skills: boolean;
    handoff: boolean;
    activity: boolean;
  }>({
    briefing: false,
    memories: false,
    timeline: false,
    skills: false,
    handoff: false,
    activity: false,
  });

  const togglePanel = (key: keyof typeof openPanels) => {
    setOpenPanels((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const [handoffDone, setHandoffDone] = useState<string>("");
  const [handoffNext, setHandoffNext] = useState<string>("");
  const [handoffFailed, setHandoffFailed] = useState<string>("");
  const [handoffVerified, setHandoffVerified] = useState<string>("");
  const [demoResult, setDemoResult] = useState<CrossAgentDemoResult | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const loadOverview = useCallback(
    async (wsId?: string, rId?: string) => {
      setLoading(true);
      try {
        const [memStatus, syncRes, memUsage] = await Promise.all([
          api.getMemoryStatus({
            workspace_id: wsId || undefined,
            repo_id: rId || undefined,
          }),
          api.listMemorySync({
            workspace_id: wsId || undefined,
            repo_id: rId || undefined,
            limit: 25,
          }),
          api.getMemoryUsage().catch(() => ({ available: false, raw: {}, error: "Unavailable" })),
        ]);
        setStatusData(memStatus);
        setSyncEvents(syncRes.events || []);
        setAudits(syncRes.audits || []);
        setUsageData(memUsage);
        if (!wsId && memStatus.scopes.workspace?.owner_id) {
          setWorkspaceId(memStatus.scopes.workspace.owner_id);
        }
      } catch (err) {
        setFeedback({
          ok: false,
          text: err instanceof Error ? err.message : "Failed to load Geniffy memory status",
        });
      } finally {
        setLoading(false);
      }
    },
    []
  );

  const loadInspection = useCallback(
    async (scope: MemoryScope, q = "", wsOverride?: string, repoOverride?: string) => {
      const targetWs = wsOverride ?? workspaceId;
      const targetRepo = repoOverride ?? repoId;
      if (scope === "repository" && !targetRepo) {
        setInspectData(null);
        return;
      }
      setInspectLoading(true);
      try {
        const [data, skRes, tlRes] = await Promise.all([
          api.inspectMemoryScope({
            scope,
            workspace_id: targetWs || undefined,
            repo_id: scope === "repository" ? targetRepo : undefined,
            q,
            limit: 25,
          }),
          api
            .listMemorySkills({
              scope,
              workspace_id: targetWs || undefined,
              repo_id: scope === "repository" ? targetRepo : undefined,
              limit: 30,
            })
            .catch(() => null),
          api
            .getMemoryTimeline({
              scope,
              workspace_id: targetWs || undefined,
              repo_id: scope === "repository" ? targetRepo : undefined,
              intention_status: "open",
              limit: 20,
            })
            .catch(() => null),
        ]);
        setInspectData(data);
        setSkillsData(skRes);
        setTimelineData(tlRes);
      } catch (err) {
        setFeedback({
          ok: false,
          text: err instanceof Error ? err.message : `Failed to inspect ${scope} memory`,
        });
      } finally {
        setInspectLoading(false);
      }
    },
    [repoId, workspaceId]
  );

  useEffect(() => {
    let mounted = true;
    async function init() {
      let defaultWs = "";
      let defaultRepo = "";
      let initialScope: MemoryScope = "repository";
      try {
        const repoList = (await api.listRepos()) as unknown as RepoOption[];
        if (mounted && Array.isArray(repoList)) {
          setRepos(repoList);
          if (repoList.length > 0) {
            let preferredId = "";
            try {
              preferredId =
                localStorage.getItem("orion_memory_selected_repo_id") ||
                localStorage.getItem("orion_active_repo_id") ||
                "";
            } catch {
              preferredId = "";
            }
            const preferred =
              repoList.find((r) => r.id === preferredId) ||
              // Prefer ORION's primary project repository over whichever repo was enrolled first.
              repoList.find((r) => r.id === "31ff31c9-4341-44d0-bd9c-22b78d020481") ||
              repoList[0];
            defaultRepo = preferred.id;
            defaultWs = preferred.workspace_id || "";
            setRepoId(defaultRepo);
            if (defaultWs) setWorkspaceId(defaultWs);
          } else {
            initialScope = "user";
            setActiveScope("user");
          }
        }
      } catch {
        initialScope = "user";
        if (mounted) setActiveScope("user");
      }
      if (mounted) {
        await loadOverview(defaultWs || undefined, defaultRepo || undefined);
        await loadInspection(initialScope, "", defaultWs, defaultRepo);
      }
    }
    void init();
    return () => {
      mounted = false;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const handlePatchScope = async (
    scope: MemoryScope,
    patch: {
      enabled?: boolean;
      auto_retrieve?: boolean;
      auto_save?: boolean;
      approval_policy?: MemoryApprovalPolicy;
      retention_days?: number;
    }
  ) => {
    setBusyAction(`patch-${scope}`);
    setFeedback(null);
    try {
      const updated = await api.updateMemorySettings({
        scope,
        workspace_id: workspaceId || undefined,
        repo_id: scope === "repository" ? repoId || undefined : undefined,
        ...patch,
      });
      setStatusData((prev) =>
        prev
          ? {
              ...prev,
              scopes: { ...prev.scopes, [scope]: updated },
            }
          : prev
      );
      setFeedback({ ok: true, text: `${SCOPE_LABELS[scope]} preferences saved.` });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save memory policy",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRetrySync = async () => {
    setBusyAction("retry");
    setFeedback(null);
    try {
      const res = await api.retryMemorySync({
        workspace_id: workspaceId || undefined,
        repo_id: repoId || undefined,
        dispatch_now: true,
      });
      setFeedback({
        ok: true,
        text: `Re-queued ${res.requeued} memory sync event(s).`,
      });
      await loadOverview(workspaceId || undefined, repoId || undefined);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to retry sync events",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleExport = async (scope: MemoryScope) => {
    setBusyAction("export");
    setFeedback(null);
    try {
      const payload = await api.exportMemoryScope({
        scope,
        workspace_id: workspaceId || undefined,
        repo_id: scope === "repository" ? repoId || undefined : undefined,
      });
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `orion-${scope}-memory-export.json`;
      anchor.click();
      URL.revokeObjectURL(url);
      setFeedback({ ok: true, text: `Exported ${SCOPE_LABELS[scope]} bundle.` });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Memory export unavailable",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSaveCorrection = async (memoryId: number) => {
    setBusyAction(`correct-${memoryId}`);
    setFeedback(null);
    try {
      await api.correctMemoryItem(activeScope, memoryId, {
        text: editingText,
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
      });
      setEditingMemoryId(null);
      setEditingText("");
      setFeedback({ ok: true, text: `Updated memory #${memoryId}.` });
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to correct memory",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleDeleteItem = async (memoryId: number) => {
    if (!window.confirm(`Permanently delete memory #${memoryId} from Geniffy?`)) return;
    setBusyAction(`del-${memoryId}`);
    setFeedback(null);
    try {
      await api.deleteMemoryItem(activeScope, memoryId, {
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
      });
      setFeedback({ ok: true, text: `Deleted memory #${memoryId}.` });
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to delete memory item",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleConfirmWipe = async () => {
    if (!deleteDialogScope) return;
    setBusyAction("wipe");
    setFeedback(null);
    try {
      await api.deleteMemoryScope(deleteDialogScope, {
        confirmation: deleteConfirmText,
        workspace_id: workspaceId || undefined,
        repo_id: deleteDialogScope === "repository" ? repoId || undefined : undefined,
      });
      setFeedback({
        ok: true,
        text: `Cleared ${SCOPE_LABELS[deleteDialogScope]} space in Geniffy.`,
      });
      setDeleteDialogScope(null);
      setDeleteConfirmText("");
      await loadOverview(workspaceId || undefined, repoId || undefined);
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to wipe memory space",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleInspectDetail = async (memoryId: number) => {
    setBusyAction(`detail-${memoryId}`);
    try {
      const detail = await api.fetchMemoryItem(activeScope, memoryId, {
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
      });
      setDetailModal(detail);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to load memory source detail",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleAskQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (askQuestion.trim().length < 4) return;
    setBusyAction("ask");
    setAskResult(null);
    try {
      const res = await api.askMemoryQuestion({
        scope: activeScope,
        question: askQuestion.trim(),
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
      });
      setAskResult({ answer: res.answer, space_id: res.space_id });
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Grounded memory query failed",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleSkillOutcome = async (skillId: number, helped: boolean) => {
    setBusyAction(`skill-${skillId}`);
    setFeedback(null);
    try {
      await api.recordMemorySkillOutcome(skillId, {
        scope: activeScope,
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
        helped,
      });
      setFeedback({ ok: true, text: `Recorded outcome (helped=${helped ? "yes" : "no"}) for Skill #${skillId}.` });
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Failed to update skill outcome" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleToggleRetireSkill = async (skillId: number, retire: boolean) => {
    setBusyAction(`skill-${skillId}`);
    setFeedback(null);
    try {
      const payload = {
        scope: activeScope,
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
      };
      if (retire) {
        await api.retireMemorySkill(skillId, payload);
      } else {
        await api.restoreMemorySkill(skillId, payload);
      }
      setFeedback({ ok: true, text: `Skill #${skillId} ${retire ? "retired" : "restored"}.` });
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Failed to update skill state" });
    } finally {
      setBusyAction(null);
    }
  };

  const handleUpdateIntention = async (intentionId: number, status: "done" | "open" | "dismissed") => {
    setBusyAction(`intent-${intentionId}`);
    setFeedback(null);
    try {
      await api.updateMemoryIntention(intentionId, {
        scope: activeScope,
        workspace_id: workspaceId || undefined,
        repo_id: activeScope === "repository" ? repoId || undefined : undefined,
        status,
      });
      setFeedback({ ok: true, text: `Intention #${intentionId} marked ${status}.` });
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({ ok: false, text: err instanceof Error ? err.message : "Failed to update intention" });
    } finally {
      setBusyAction(null);
    }
  };

  const pickRecordSummary = (rec: Record<string, unknown>): string => {
    const extractFromValue = (val: unknown, depth = 0): string | null => {
      if (depth > 2 || val == null) return null;
      if (typeof val === "string") {
        const trimmed = val.trim();
        if (!trimmed) return null;
        if (trimmed.startsWith("{") && trimmed.endsWith("}")) {
          try {
            return extractFromValue(JSON.parse(trimmed), depth + 1);
          } catch {
            return trimmed.slice(0, 240);
          }
        }
        return trimmed.slice(0, 240);
      }
      if (Array.isArray(val) && val.length > 0) {
        return extractFromValue(val[0], depth + 1);
      }
      if (typeof val === "object") {
        const obj = val as Record<string, unknown>;
        for (const k of ["title", "what", "text", "summary", "lesson", "description", "state", "now", "open", "next_steps", "decisions", "content", "name"]) {
          const found = extractFromValue(obj[k], depth + 1);
          if (found) return found;
        }
      }
      return null;
    };
    return extractFromValue(rec) || "Active item";
  };

  const handleSaveHandoff = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!repoId) {
      setFeedback({ ok: false, text: "Select a repository first to save a structured handoff." });
      return;
    }
    setBusyAction("handoff");
    setFeedback(null);
    try {
      const res = await api.createSessionHandoff({
        repo_id: repoId,
        workspace_id: workspaceId || undefined,
        context: `Repository handoff submitted from ORION Settings for repository ${repoId}.`,
        objective: handoffDone.trim(),
        completed: handoffDone.trim(),
        decisions: handoffFailed.trim() || "None recorded in this session.",
        evidence: handoffVerified.trim(),
        unresolved: "None reported.",
        next_actions: handoffNext.trim(),
        source_agent: "orion",
        destination_agent: "all-agents",
        done: handoffDone.trim(),
        next_steps: handoffNext.trim(),
        failed_approaches: handoffFailed.trim() || "None recorded in this session.",
        verified_knowledge: handoffVerified.trim(),
        dispatch_now: true,
        wait_for_indexing: true,
      });
      const synced = res.status === "SYNCED";
      setFeedback({
        ok: synced,
        text: synced
          ? `Structured handoff synced (space ${res.space_id}).`
          : `Structured handoff not confirmed remotely yet (status: ${res.status}${res.last_error ? ` — ${res.last_error}` : ""}).`,
      });
      if (synced) {
        setHandoffDone("");
        setHandoffNext("");
        setHandoffFailed("");
        setHandoffVerified("");
      }
      await loadOverview(workspaceId || undefined, repoId || undefined);
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      setFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save session handoff",
      });
    } finally {
      setBusyAction(null);
    }
  };

  const handleRunCrossAgentDemo = async () => {
    if (!repoId) {
      setFeedback({ ok: false, text: "Select a repository before running the cross-agent demo." });
      return;
    }
    setBusyAction("demo");
    setFeedback(null);
    setDemoError(null);
    try {
      const res = await api.runCrossAgentDemo({
        repo_id: repoId,
        workspace_id: workspaceId || undefined,
        wait_for_indexing: true,
      });
      setDemoResult(res);
      setFeedback({
        ok: true,
        text: `Cross-agent continuity verified via Geniffy space ${res.space_id || "(project)"}.`,
      });
      await loadOverview(workspaceId || undefined, repoId || undefined);
      await loadInspection(activeScope, searchQuery);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Cross-agent Geniffy demo unavailable";
      setDemoError(msg);
      setFeedback({
        ok: false,
        text: msg,
      });
    } finally {
      setBusyAction(null);
    }
  };

  const connColor = statusData?.connected
    ? "#4CAF74"
    : statusData?.connection_status === "disabled"
      ? "#9CA3AF"
      : "#E6A23C";

  const scopeConfigForCard = (scope: MemoryScope): MemoryScopeConfig | null =>
    statusData?.scopes?.[scope] || null;

  if (loading && !statusData) {
    return (
      <div className="flex items-center gap-2 py-8 text-sm" style={{ color: "var(--orion-text-secondary)" }}>
        <Loader2 className="h-4 w-4 animate-spin" style={{ color: "var(--orion-accent)" }} />
        <span>Loading Memory &amp; Context configuration...</span>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {feedback && (
        <div
          className="rounded-lg px-3.5 py-2 text-[13px]"
          style={{
            backgroundColor: feedback.ok ? "rgba(76, 175, 116, 0.12)" : "rgba(217, 107, 107, 0.14)",
            color: feedback.ok ? "#4CAF74" : "#D96B6B",
          }}
        >
          {feedback.text}
        </div>
      )}

      {/* Safety Banner */}
      <div
        className="flex items-start gap-2.5 rounded-lg px-3.5 py-2.5 text-[12.5px]"
        style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
      >
        <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5" style={{ color: "var(--orion-accent)" }} />
        <span style={{ color: "var(--orion-text-secondary)" }}>
          Geniffy stores sanitized, isolated semantic engineering summaries as historical context only. PostgreSQL remains ORION&apos;s authoritative operational store, secrets are stripped before upload, and historical memory never overrides security checks or live repository evidence.
        </span>
      </div>

      {/* Dashboard Cards */}
      <SettingsSection
        title="Geniffy Connection & Sync Status"
        description="Live backend integration state across User, Workspace, and Repository memory spaces."
      >
        <div
          id="memory-sync-dashboard"
          className={`grid grid-cols-1 md:grid-cols-3 gap-3 p-4 rounded-xl ${
            highlightId === "memory-sync-dashboard" ? "ring-1 ring-[var(--orion-accent)]" : ""
          }`}
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <div className="space-y-1">
            <div className="text-[11px] uppercase tracking-wide" style={{ color: "var(--orion-text-muted)" }}>
              Geniffy Engine
            </div>
            <div className="flex items-center gap-2 text-sm font-semibold" style={{ color: connColor }}>
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: connColor }}
              />
              <span>
                {statusData?.connected
                  ? "Connected"
                  : statusData?.backend_enabled
                    ? statusData.connection_status.replace("_", " ").toUpperCase()
                    : "Disabled (GENIFFY_ENABLED=false)"}
              </span>
            </div>
            <div className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              Env: <span className="font-mono">{statusData?.environment || "staging"}</span>
              {statusData?.circuit_open ? " · Circuit breaker open" : ""}
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[11px] uppercase tracking-wide" style={{ color: "var(--orion-text-muted)" }}>
              Synchronization Queue
            </div>
            <div className="flex flex-wrap gap-2 text-xs">
              <span className="rounded px-2 py-0.5 bg-emerald-500/10 text-emerald-400">
                Synced: {statusData?.sync_counts?.synced ?? 0}
              </span>
              <span className="rounded px-2 py-0.5 bg-amber-500/10 text-amber-300">
                Pending: {statusData?.sync_counts?.pending ?? 0}
              </span>
              <span className="rounded px-2 py-0.5 bg-red-500/10 text-red-400">
                Failed: {(statusData?.sync_counts?.failed ?? 0) + (statusData?.sync_counts?.dead_letter ?? 0)}
              </span>
            </div>
            <div className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              Last sync: {formatTime(statusData?.last_synced_at)}
            </div>
          </div>

          <div className="space-y-1">
            <div className="text-[11px] uppercase tracking-wide" style={{ color: "var(--orion-text-muted)" }}>
              Retrieval &amp; Usage
            </div>
            <div className="text-xs" style={{ color: "var(--orion-text)" }}>
              Last retrieval: {formatTime(statusData?.last_retrieval_at)}
            </div>
            <div className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              {usageData?.available
                ? `Geniffy quota active (${Object.keys(usageData.raw).slice(0, 2).map((k) => `${k}: ${String(usageData.raw[k])}`).join(" · ") || "tracked"})`
                : usageData?.error || "Usage reported when connected"}
            </div>
          </div>
        </div>

        <div
          className="mt-3 rounded-lg p-3 text-xs space-y-2"
          style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            <span style={{ color: "var(--orion-text-muted)" }}>Active project space:</span>
            <span className="font-mono" style={{ color: "var(--orion-text)" }}>
              {statusData?.active_project_space || statusData?.scopes.repository?.space_id || statusData?.scopes.workspace?.space_id || statusData?.scopes.user?.space_id || "Not mapped yet"}
            </span>
            {statusData?.project_identity && (
              <span style={{ color: "var(--orion-text-secondary)" }}>
                Project <span className="font-mono">{statusData.project_identity.project_id}</span> · GitHub repo{" "}
                <span className="font-mono">{statusData.project_identity.github_repository_id || statusData.project_identity.repository_name}</span>
              </span>
            )}
          </div>
          {statusData?.interoperability && statusData.interoperability.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <span style={{ color: "var(--orion-text-muted)" }}>Agent interoperability:</span>
              {statusData.interoperability.map((a) => {
                const blocked = a.status === "blocked_by_external_configuration";
                const dot = a.verified ? "#4CAF74" : blocked ? "#D96B6B" : "#E6A23C";
                return (
                  <span
                    key={a.agent}
                    title={a.detail}
                    className="rounded px-2 py-0.5 font-mono"
                    style={{
                      backgroundColor: a.verified
                        ? "rgba(76, 175, 116, 0.15)"
                        : blocked
                          ? "rgba(217, 107, 107, 0.15)"
                          : "rgba(230, 162, 60, 0.15)",
                      color: dot,
                    }}
                  >
                    {a.agent}: {formatAgentStatus(a.status)}
                  </span>
                );
              })}
            </div>
          )}
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <label className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              Repository Scope:
            </label>
            <select
              value={repoId}
              onChange={(e) => {
                const nextRepo = e.target.value;
                const matched = repos.find((r) => r.id === nextRepo);
                const nextWs = matched?.workspace_id || workspaceId;
                setRepoId(nextRepo);
                try {
                  localStorage.setItem("orion_memory_selected_repo_id", nextRepo);
                } catch {
                  // Ignore storage errors
                }
                if (nextWs) setWorkspaceId(nextWs);
                void loadOverview(nextWs || undefined, nextRepo || undefined);
                if (activeScope === "repository") {
                  void loadInspection("repository", searchQuery, nextWs, nextRepo);
                }
              }}
              className="rounded-lg px-2.5 py-1.5 text-xs focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            >
              {repos.length === 0 ? (
                <option value="">No enrolled repository selected</option>
              ) : (
                repos.map((repo) => {
                  const hasDup = repos.filter((r) => r.full_name === repo.full_name).length > 1;
                  return (
                    <option key={repo.id} value={repo.id}>
                      {hasDup ? `${repo.full_name} (${repo.id.slice(0, 8)})` : repo.full_name}
                    </option>
                  );
                })
              )}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                void loadOverview(workspaceId || undefined, repoId || undefined);
                void loadInspection(activeScope, searchQuery);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--orion-surface)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Refresh</span>
            </button>
            <button
              type="button"
              disabled={busyAction === "retry"}
              onClick={() => void handleRetrySync()}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              {busyAction === "retry" ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Database className="h-3.5 w-3.5" />
              )}
              <span>Retry Pending / Failed Sync</span>
            </button>
          </div>
        </div>
      </SettingsSection>

      {/* Scope Policy Controls */}
      <SettingsSection
        title="Memory Scopes & Governance"
        description="Control persistence, retrieval, approval gating, and retention independently per isolated scope."
      >
        <div
          id="memory-controls"
          className={`space-y-4 ${highlightId === "memory-controls" ? "ring-1 ring-[var(--orion-accent)] rounded-lg p-2" : ""}`}
        >
          {(["user", "workspace", "repository"] as MemoryScope[]).map((scope) => {
            const cfg = scopeConfigForCard(scope);
            const unavailable = !cfg;
            return (
              <div
                key={scope}
                className="rounded-xl p-4 space-y-3"
                style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <Brain className="h-4 w-4" style={{ color: "var(--orion-accent)" }} />
                      <span className="text-sm font-medium" style={{ color: "var(--orion-text)" }}>
                        {SCOPE_LABELS[scope]}
                      </span>
                    </div>
                    <p className="text-xs mt-0.5" style={{ color: "var(--orion-text-secondary)" }}>
                      {cfg
                        ? `Space: ${cfg.space_id}${cfg.deletion_pending ? " · Deletion retry pending" : ""}`
                        : "Select or join a workspace/repository to manage this scope."}
                    </p>
                  </div>
                  {cfg && (
                    <SettingsSwitch
                      checked={cfg.enabled}
                      disabled={busyAction === `patch-${scope}`}
                      onChange={(val) => void handlePatchScope(scope, { enabled: val })}
                    />
                  )}
                </div>

                {!unavailable && cfg && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-white/5">
                    <SettingsRow
                      label="Automatic Context Retrieval"
                      description="Retrieve relevant historical notes before tasks."
                    >
                      <SettingsSwitch
                        checked={cfg.auto_retrieve}
                        disabled={!cfg.enabled || busyAction === `patch-${scope}`}
                        onChange={(val) => void handlePatchScope(scope, { auto_retrieve: val })}
                      />
                    </SettingsRow>
                    <SettingsRow
                      label="Automatic Memory Saving"
                      description="Queue verified engineering outcomes asynchronously."
                    >
                      <SettingsSwitch
                        checked={cfg.auto_save}
                        disabled={!cfg.enabled || busyAction === `patch-${scope}`}
                        onChange={(val) => void handlePatchScope(scope, { auto_save: val })}
                      />
                    </SettingsRow>
                    <SettingsRow
                      label="Memory Approval Policy"
                      description="Governs which outcomes sync automatically."
                    >
                      <select
                        value={cfg.approval_policy}
                        disabled={!cfg.enabled || busyAction === `patch-${scope}`}
                        onChange={(e) =>
                          void handlePatchScope(scope, {
                            approval_policy: e.target.value as MemoryApprovalPolicy,
                          })
                        }
                        className="rounded-lg px-2.5 py-1 text-xs focus:outline-none"
                        style={{
                          backgroundColor: "var(--orion-input)",
                          color: "var(--orion-text)",
                          border: "1px solid var(--orion-border)",
                        }}
                      >
                        <option value="auto_verified_only">Verified Fixes Only (Recommended)</option>
                        <option value="auto_all_sanitized">All Sanitized Outcomes</option>
                        <option value="manual_approval">Require Manual Sync Retry</option>
                      </select>
                    </SettingsRow>
                    <SettingsRow
                      label="Retention Target (Days)"
                      description="Policy window applied to automated cleanup."
                    >
                      <input
                        type="number"
                        min={7}
                        max={3650}
                        defaultValue={cfg.retention_days ?? 180}
                        onBlur={(e) => {
                          const parsed = Number.parseInt(e.target.value, 10);
                          if (!Number.isNaN(parsed) && parsed >= 7 && parsed !== cfg.retention_days) {
                            void handlePatchScope(scope, { retention_days: parsed });
                          }
                        }}
                        className="w-24 rounded-lg px-2.5 py-1 text-xs focus:outline-none"
                        style={{
                          backgroundColor: "var(--orion-input)",
                          color: "var(--orion-text)",
                          border: "1px solid var(--orion-border)",
                        }}
                      />
                    </SettingsRow>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </SettingsSection>

      {/* Memory Inspector, Search, Correction, Export, and Wipe */}
      <SettingsSection
        title="Inspect, Search & Manage Memories"
        description="Search or inspect live Geniffy memories, fix inaccurate notes, export JSON, or wipe an entire isolated space."
      >
        <div
          id="memory-inspector"
          className={`space-y-4 rounded-xl p-4 ${
            highlightId === "memory-inspector" ? "ring-1 ring-[var(--orion-accent)]" : ""
          }`}
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              {(["repository", "workspace", "user"] as MemoryScope[]).map((sc) => (
                <button
                  key={sc}
                  type="button"
                  onClick={() => {
                    setActiveScope(sc);
                    void loadInspection(sc, searchQuery);
                  }}
                  className="rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
                  style={{
                    backgroundColor: activeScope === sc ? "var(--orion-accent)" : "var(--orion-input)",
                    color: activeScope === sc ? "var(--orion-accent-foreground)" : "var(--orion-text)",
                  }}
                >
                  {SCOPE_LABELS[sc]}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busyAction === "export"}
                onClick={() => void handleExport(activeScope)}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-input)",
                  color: "var(--orion-text)",
                  border: "1px solid var(--orion-border)",
                }}
              >
                <Download className="h-3.5 w-3.5" />
                <span>Export JSON</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setDeleteDialogScope(activeScope);
                  setDeleteConfirmText("");
                }}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer text-red-400 border border-red-500/30 bg-red-500/10"
              >
                <Trash2 className="h-3.5 w-3.5" />
                <span>Delete Scope</span>
              </button>
            </div>
          </div>

          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setOpenPanels((prev) => ({ ...prev, memories: true }));
              void loadInspection(activeScope, searchQuery);
            }}
          >
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={`Search ${SCOPE_LABELS[activeScope].toLowerCase()} (e.g., vulnerability, dependency, migration)...`}
              className="flex-1 rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <button
              type="submit"
              disabled={inspectLoading}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              {inspectLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
              <span>Search</span>
            </button>
          </form>

          {inspectData?.briefing && (
            <div className="rounded-lg" style={{ backgroundColor: "var(--orion-input)" }}>
              <button
                type="button"
                onClick={() => togglePanel("briefing")}
                className="w-full flex items-center justify-between px-3 py-2 text-xs font-semibold cursor-pointer"
                style={{ color: "var(--orion-text)" }}
              >
                <span>Briefing Snapshot</span>
                <span className="inline-flex items-center gap-1 text-[11px] font-normal" style={{ color: "var(--orion-text-secondary)" }}>
                  {openPanels.briefing ? "Hide" : "Show"}
                  {openPanels.briefing ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                </span>
              </button>
              {openPanels.briefing && (
                <div
                  className="px-3 pb-3 text-xs whitespace-pre-wrap max-h-56 overflow-y-auto border-t border-white/5 pt-2"
                  style={{ color: "var(--orion-text-secondary)" }}
                >
                  {inspectData.briefing}
                </div>
              )}
            </div>
          )}

          {activeScope === "repository" && inspectData?.highlights && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              <div className="rounded-lg p-3 text-xs space-y-1" style={{ backgroundColor: "var(--orion-input)" }}>
                <div className="font-semibold" style={{ color: "var(--orion-text)" }}>
                  Latest Structured Handoff
                </div>
                <div className="line-clamp-3" style={{ color: "var(--orion-text-secondary)" }}>
                  {inspectData.highlights.latest_handoff?.text || "No session handoff recorded yet."}
                </div>
              </div>
              <div className="rounded-lg p-3 text-xs space-y-1" style={{ backgroundColor: "var(--orion-input)" }}>
                <div className="font-semibold text-emerald-400">Latest Verified Fix</div>
                <div className="line-clamp-3" style={{ color: "var(--orion-text-secondary)" }}>
                  {inspectData.highlights.latest_verified_fix?.text || "No verified repair stored yet."}
                </div>
              </div>
              <div className="rounded-lg p-3 text-xs space-y-1" style={{ backgroundColor: "var(--orion-input)" }}>
                <div className="font-semibold text-amber-300">
                  Failed Approaches ({inspectData.highlights.outstanding_failed_attempts.length})
                </div>
                <div className="line-clamp-3" style={{ color: "var(--orion-text-secondary)" }}>
                  {inspectData.highlights.outstanding_failed_attempts[0]?.text || "No failed repair attempts recorded."}
                </div>
              </div>
            </div>
          )}

          <form className="flex items-center gap-2" onSubmit={(e) => void handleAskQuestion(e)}>
            <input
              type="text"
              value={askQuestion}
              onChange={(e) => setAskQuestion(e.target.value)}
              placeholder={`Ask Geniffy a grounded engineering question over ${SCOPE_LABELS[activeScope].toLowerCase()}...`}
              className="flex-1 rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <button
              type="submit"
              disabled={busyAction === "ask"}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            >
              {busyAction === "ask" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
              <span>Ask Geniffy</span>
            </button>
          </form>

          {askResult && (
            <div
              className="rounded-lg p-3 text-xs space-y-1"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid rgba(76, 175, 116, 0.35)" }}
            >
              <div className="font-semibold text-emerald-400">Grounded Answer (Space: {askResult.space_id})</div>
              <p className="whitespace-pre-wrap" style={{ color: "var(--orion-text)" }}>
                {askResult.answer}
              </p>
            </div>
          )}

          {inspectLoading ? (
            <div className="py-2 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              Fetching memories...
            </div>
          ) : inspectData?.error ? (
            <div className="py-2 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              {inspectData.error}
            </div>
          ) : !inspectData || inspectData.memories.length === 0 ? (
            <div className="py-2 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              No memories found in this scope yet. Completed investigations and verified repairs will appear here once synchronized.
            </div>
          ) : (
            <div className="rounded-lg" style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}>
              <button
                type="button"
                onClick={() => togglePanel("memories")}
                className="w-full flex items-center justify-between px-3 py-2.5 text-xs font-medium cursor-pointer"
                style={{ color: "var(--orion-text)" }}
              >
                <span>
                  Stored Memories ({inspectData.memories.length} shown{inspectData.total > inspectData.memories.length ? ` of ${inspectData.total}` : ""})
                </span>
                <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                  {openPanels.memories ? "Hide list" : "Browse / Edit"}
                  {openPanels.memories ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                </span>
              </button>
              {openPanels.memories && (
                <div className="space-y-2 p-3 pt-2 max-h-96 overflow-y-auto border-t border-white/5">
                  {inspectData.memories.map((item) => (
                    <div
                      key={item.id}
                      className="rounded-lg p-3 space-y-2"
                      style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-[11px] font-mono" style={{ color: "var(--orion-text-muted)" }}>
                          #{item.id} · {item.kind}
                          {item.status === "clash" ? " · CONFLICT" : ""}
                          {item.learned_at ? ` · ${formatTime(item.learned_at)}` : ""}
                          {item.labels?.agent_source ? ` · agent: ${item.labels.agent_source}` : ""}
                          {item.labels?.memory_type ? ` · ${item.labels.memory_type}` : ""}
                          {item.labels?.verification_status ? ` · ${item.labels.verification_status}` : ""}
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => void handleInspectDetail(item.id)}
                            className="text-xs hover:underline inline-flex items-center gap-1 cursor-pointer"
                            style={{ color: "var(--orion-text-secondary)" }}
                          >
                            <Eye className="h-3 w-3" />
                            <span>Inspect</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingMemoryId(item.id);
                              setEditingText(item.text);
                            }}
                            className="text-xs hover:underline inline-flex items-center gap-1 cursor-pointer"
                            style={{ color: "var(--orion-accent)" }}
                          >
                            <Edit3 className="h-3 w-3" />
                            <span>Correct</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleDeleteItem(item.id)}
                            className="text-xs text-red-400 hover:underline inline-flex items-center gap-1 cursor-pointer"
                          >
                            <Trash2 className="h-3 w-3" />
                            <span>Delete</span>
                          </button>
                        </div>
                      </div>

                      {editingMemoryId === item.id ? (
                        <div className="space-y-2">
                          <textarea
                            rows={3}
                            value={editingText}
                            onChange={(e) => setEditingText(e.target.value)}
                            className="w-full rounded-lg p-2 text-xs focus:outline-none"
                            style={{
                              backgroundColor: "var(--orion-input)",
                              color: "var(--orion-text)",
                              border: "1px solid var(--orion-border)",
                            }}
                          />
                          <div className="flex items-center gap-2 justify-end">
                            <button
                              type="button"
                              onClick={() => setEditingMemoryId(null)}
                              className="rounded px-2.5 py-1 text-xs cursor-pointer"
                              style={{ color: "var(--orion-text-secondary)" }}
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              disabled={busyAction === `correct-${item.id}`}
                              onClick={() => void handleSaveCorrection(item.id)}
                              className="inline-flex items-center gap-1 rounded px-2.5 py-1 text-xs font-medium cursor-pointer"
                              style={{
                                backgroundColor: "var(--orion-accent)",
                                color: "var(--orion-accent-foreground)",
                              }}
                            >
                              <Check className="h-3 w-3" />
                              <span>Save Correction</span>
                            </button>
                          </div>
                        </div>
                      ) : (
                        <p className="text-xs whitespace-pre-wrap" style={{ color: "var(--orion-text)" }}>
                          {item.text}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </SettingsSection>

      {/* Geniffy Timeline & State (Optional Collapsible) */}
      <SettingsSection
        title="Timeline & Engineering State"
        description="Structured active focus, open intentions, learned lessons, and recent episodes from Geniffy."
      >
        <div
          className="rounded-xl"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <button
            type="button"
            onClick={() => togglePanel("timeline")}
            className="w-full flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs cursor-pointer"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium" style={{ color: "var(--orion-text)" }}>
                Timeline Summary ({SCOPE_LABELS[activeScope]})
              </span>
              <span className="rounded px-2 py-0.5 bg-white/5" style={{ color: "var(--orion-text-secondary)" }}>
                Open Intentions: {timelineData?.intentions.length ?? 0}
              </span>
              <span className="rounded px-2 py-0.5 bg-emerald-500/10 text-emerald-400">
                Lessons: {timelineData?.lessons.length ?? 0}
              </span>
              <span className="rounded px-2 py-0.5 bg-white/5" style={{ color: "var(--orion-text-secondary)" }}>
                Due: {timelineData?.now.length ?? 0} · Episodes: {timelineData?.episodes.length ?? 0}
              </span>
            </div>
            <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              {openPanels.timeline ? "Hide" : "Open"}
              {openPanels.timeline ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          </button>

          {openPanels.timeline && (
            <div className="p-4 pt-3 border-t border-white/5 space-y-4">
              {!timelineData ||
              (timelineData.now.length === 0 &&
                timelineData.intentions.length === 0 &&
                timelineData.lessons.length === 0 &&
                timelineData.episodes.length === 0) ? (
                <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                  No timeline items recorded yet in {SCOPE_LABELS[activeScope].toLowerCase()}. Active tasks, lessons, and intentions appear here automatically as sessions sync.
                </p>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="rounded-lg p-3 space-y-2" style={{ backgroundColor: "var(--orion-input)" }}>
                    <div className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
                      Open Intentions ({timelineData.intentions.length})
                    </div>
                    {timelineData.intentions.length === 0 ? (
                      <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                        No pending intentions.
                      </p>
                    ) : (
                      <div className="space-y-2 max-h-56 overflow-y-auto">
                        {timelineData.intentions.slice(0, 6).map((item, idx) => {
                          const iid = typeof item.id === "number" ? item.id : Number(item.id || 0);
                          return (
                            <div
                              key={iid || idx}
                              className="flex items-start justify-between gap-2 rounded p-2 text-xs"
                              style={{ backgroundColor: "var(--orion-surface)" }}
                            >
                              <span style={{ color: "var(--orion-text)" }}>{pickRecordSummary(item)}</span>
                              {iid > 0 && (
                                <button
                                  type="button"
                                  disabled={busyAction === `intent-${iid}`}
                                  onClick={() => void handleUpdateIntention(iid, "done")}
                                  className="shrink-0 rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                                >
                                  Mark Done
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  <div className="rounded-lg p-3 space-y-2" style={{ backgroundColor: "var(--orion-input)" }}>
                    <div className="text-xs font-semibold text-emerald-400">
                      Learned Lessons ({timelineData.lessons.length})
                    </div>
                    {timelineData.lessons.length === 0 ? (
                      <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                        No engineering lessons extracted yet.
                      </p>
                    ) : (
                      <ul className="space-y-1.5 text-xs max-h-56 overflow-y-auto" style={{ color: "var(--orion-text-secondary)" }}>
                        {timelineData.lessons.slice(0, 6).map((item, idx) => (
                          <li key={idx} className="rounded p-2" style={{ backgroundColor: "var(--orion-surface)" }}>
                            {pickRecordSummary(item)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="rounded-lg p-3 space-y-2" style={{ backgroundColor: "var(--orion-input)" }}>
                    <div className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
                      Due / Active Now ({timelineData.now.length})
                    </div>
                    {timelineData.now.length === 0 ? (
                      <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                        Nothing currently due.
                      </p>
                    ) : (
                      <ul className="space-y-1.5 text-xs max-h-56 overflow-y-auto" style={{ color: "var(--orion-text-secondary)" }}>
                        {timelineData.now.slice(0, 5).map((item, idx) => (
                          <li key={idx} className="rounded p-2" style={{ backgroundColor: "var(--orion-surface)" }}>
                            {pickRecordSummary(item)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="rounded-lg p-3 space-y-2" style={{ backgroundColor: "var(--orion-input)" }}>
                    <div className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
                      Recent Episodes ({timelineData.episodes.length})
                    </div>
                    {timelineData.episodes.length === 0 ? (
                      <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                        No timeline episodes recorded yet.
                      </p>
                    ) : (
                      <ul className="space-y-1.5 text-xs max-h-56 overflow-y-auto" style={{ color: "var(--orion-text-secondary)" }}>
                        {timelineData.episodes.slice(0, 5).map((item, idx) => (
                          <li key={idx} className="rounded p-2" style={{ backgroundColor: "var(--orion-surface)" }}>
                            {pickRecordSummary(item)}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </SettingsSection>

      {/* Geniffy Repair Playbook Skills (Optional Collapsible) */}
      <SettingsSection
        title="Repair Playbook Skills"
        description="Reusable Geniffy repair skills automatically matched during CI & security remediation, with verified outcome feedback."
      >
        <div
          className="rounded-xl"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <button
            type="button"
            onClick={() => togglePanel("skills")}
            className="w-full flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs cursor-pointer"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium" style={{ color: "var(--orion-text)" }}>
                Playbook Skills ({SCOPE_LABELS[activeScope]})
              </span>
              <span className="rounded px-2 py-0.5 bg-emerald-500/10 text-emerald-400">
                Active: {skillsData?.active.length ?? 0}
              </span>
              <span className="rounded px-2 py-0.5 bg-white/5" style={{ color: "var(--orion-text-secondary)" }}>
                Retired: {skillsData?.retired.length ?? 0}
              </span>
            </div>
            <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              {openPanels.skills ? "Hide" : "Open"}
              {openPanels.skills ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          </button>

          {openPanels.skills && (
            <div className="p-4 pt-3 border-t border-white/5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setShowRetiredSkills(false)}
                    className="rounded-lg px-2.5 py-1 font-medium cursor-pointer"
                    style={{
                      backgroundColor: !showRetiredSkills ? "var(--orion-accent)" : "var(--orion-input)",
                      color: !showRetiredSkills ? "var(--orion-accent-foreground)" : "var(--orion-text)",
                    }}
                  >
                    Active ({skillsData?.active.length ?? 0})
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowRetiredSkills(true)}
                    className="rounded-lg px-2.5 py-1 font-medium cursor-pointer"
                    style={{
                      backgroundColor: showRetiredSkills ? "var(--orion-accent)" : "var(--orion-input)",
                      color: showRetiredSkills ? "var(--orion-accent-foreground)" : "var(--orion-text)",
                    }}
                  >
                    Retired ({skillsData?.retired.length ?? 0})
                  </button>
                </div>
                {skillsData?.report && Object.keys(skillsData.report).length > 0 && (
                  <div className="text-[11px] font-mono" style={{ color: "var(--orion-text-secondary)" }}>
                    {Object.entries(skillsData.report)
                      .slice(0, 4)
                      .map(([k, v]) => `${k}: ${String(v)}`)
                      .join(" · ")}
                  </div>
                )}
              </div>

              {(() => {
                const items = showRetiredSkills ? skillsData?.retired || [] : skillsData?.active || [];
                if (items.length === 0) {
                  return (
                    <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                      {showRetiredSkills
                        ? "No retired skills in this scope."
                        : "No active Geniffy skills learned yet for this scope. Verified CI and security repairs automatically build reusable playbooks over time."}
                    </p>
                  );
                }
                return (
                  <div className="space-y-2 max-h-80 overflow-y-auto">
                    {items.map((sk) => (
                      <div
                        key={sk.id}
                        className="rounded-lg p-3 space-y-2"
                        style={{ backgroundColor: "var(--orion-input)", border: "1px solid var(--orion-border)" }}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="text-xs font-semibold" style={{ color: "var(--orion-text)" }}>
                              #{sk.id} · {sk.name || sk.title}
                            </div>
                            {sk.description && (
                              <p className="text-xs mt-0.5" style={{ color: "var(--orion-text-secondary)" }}>
                                {sk.description}
                              </p>
                            )}
                          </div>
                          <div className="flex items-center gap-1.5">
                            {!showRetiredSkills && (
                              <>
                                <button
                                  type="button"
                                  disabled={busyAction === `skill-${sk.id}`}
                                  onClick={() => void handleSkillOutcome(sk.id, true)}
                                  className="rounded px-2 py-0.5 text-[11px] cursor-pointer bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                                >
                                  Helped
                                </button>
                                <button
                                  type="button"
                                  disabled={busyAction === `skill-${sk.id}`}
                                  onClick={() => void handleSkillOutcome(sk.id, false)}
                                  className="rounded px-2 py-0.5 text-[11px] cursor-pointer bg-amber-500/15 text-amber-300 border border-amber-500/30"
                                >
                                  Didn&apos;t Help
                                </button>
                              </>
                            )}
                            <button
                              type="button"
                              disabled={busyAction === `skill-${sk.id}`}
                              onClick={() => void handleToggleRetireSkill(sk.id, !showRetiredSkills)}
                              className="rounded px-2 py-0.5 text-[11px] cursor-pointer"
                              style={{
                                backgroundColor: "var(--orion-surface)",
                                color: "var(--orion-text-secondary)",
                                border: "1px solid var(--orion-border)",
                              }}
                            >
                              {showRetiredSkills ? "Restore" : "Retire"}
                            </button>
                          </div>
                        </div>
                        {sk.fix_summary && (
                          <div className="text-xs whitespace-pre-wrap" style={{ color: "var(--orion-text)" }}>
                            {sk.fix_summary}
                          </div>
                        )}
                        {sk.steps.length > 0 && (
                          <ul className="list-disc pl-4 space-y-0.5 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                            {sk.steps.map((st, idx) => (
                              <li key={idx}>{st}</li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ))}
                  </div>
                );
              })()}
            </div>
          )}
        </div>
      </SettingsSection>

      {/* Structured Handoff & Buildathon Cross-Agent Continuity Demo (Optional Collapsible) */}
      <SettingsSection
        title="Session Handoff & Cross-Agent Continuity"
        description="Record an explicit DONE/NEXT/FAILED/VERIFIED handoff or run a live two-agent continuity verification via Geniffy."
      >
        <div
          className="rounded-xl"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <button
            type="button"
            onClick={() => togglePanel("handoff")}
            className="w-full flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs cursor-pointer"
          >
            <span className="font-medium" style={{ color: "var(--orion-text)" }}>
              Manual Handoff Form &amp; Cross-Agent Verification Demo
            </span>
            <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              {openPanels.handoff ? "Hide" : "Open"}
              {openPanels.handoff ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          </button>

          {openPanels.handoff && (
            <div className="p-4 pt-3 border-t border-white/5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
              Runs Agent A (failed attempt + verified fix + structured handoff) then starts fresh Agent B with zero Postgres chat history.
            </div>
            <button
              type="button"
              disabled={!repoId || busyAction === "demo"}
              onClick={() => void handleRunCrossAgentDemo()}
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-45"
              style={{ backgroundColor: "var(--orion-accent)", color: "var(--orion-accent-foreground)" }}
            >
              {busyAction === "demo" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              <span>Run Live Cross-Agent Demo</span>
            </button>
          </div>

          {demoError && (
            <div
              className="rounded-lg p-3 text-xs"
              style={{ backgroundColor: "rgba(217, 107, 107, 0.14)", border: "1px solid rgba(217, 107, 107, 0.35)", color: "#D96B6B" }}
            >
              {demoError}
            </div>
          )}

          {demoResult && (
            <div
              className="rounded-lg p-3 space-y-2 text-xs"
              style={{ backgroundColor: "var(--orion-input)", border: "1px solid rgba(76, 175, 116, 0.35)" }}
            >
              <div className="font-semibold text-emerald-400">
                Cross-Agent Continuity Verified ({demoResult.repository} · Space: {demoResult.space_id})
              </div>
              <div style={{ color: "var(--orion-text-secondary)" }}>
                Agent A ({demoResult.agent_a.session_id}) synced {demoResult.agent_a.sync.synced ?? 0} memories → Fresh Agent B ({demoResult.agent_b.session_id}, history reused: {String(demoResult.agent_b.conversation_history_reused)}) retrieved {demoResult.agent_b.memory_count} memories (failed: {demoResult.agent_b.failed_attempts_count}, verified: {demoResult.agent_b.verified_fixes_count}, handoffs: {demoResult.agent_b.handoffs_count}).
              </div>
            </div>
          )}

          <form className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-white/5" onSubmit={(e) => void handleSaveHandoff(e)}>
            <input
              type="text"
              required
              minLength={8}
              value={handoffDone}
              onChange={(e) => setHandoffDone(e.target.value)}
              placeholder="DONE: What was completed..."
              className="rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
            />
            <input
              type="text"
              required
              minLength={4}
              value={handoffNext}
              onChange={(e) => setHandoffNext(e.target.value)}
              placeholder="NEXT: Immediate next step for Agent B..."
              className="rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
            />
            <input
              type="text"
              value={handoffFailed}
              onChange={(e) => setHandoffFailed(e.target.value)}
              placeholder="FAILED APPROACHES: What failed & why..."
              className="rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
            />
            <input
              type="text"
              required
              minLength={8}
              value={handoffVerified}
              onChange={(e) => setHandoffVerified(e.target.value)}
              placeholder="VERIFIED KNOWLEDGE: Proven by tests/files..."
              className="rounded-lg px-3 py-1.5 text-xs focus:outline-none"
              style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
            />
            <div className="md:col-span-2 flex justify-end">
              <button
                type="submit"
                disabled={!repoId || busyAction === "handoff"}
                className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer disabled:opacity-45"
                style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text)", border: "1px solid var(--orion-border)" }}
              >
                {busyAction === "handoff" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <GitBranch className="h-3.5 w-3.5" />}
                <span>Save Structured Handoff</span>
              </button>
            </div>
          </form>
            </div>
          )}
        </div>
      </SettingsSection>

      {/* Recent Sync & Audit Log (Optional Collapsible) */}
      <SettingsSection
        title="Recent Memory Synchronization & Audit Activity"
        description="Transactional outbox sync records and authorization-checked operations."
      >
        <div
          className="rounded-xl"
          style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
        >
          <button
            type="button"
            onClick={() => togglePanel("activity")}
            className="w-full flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs cursor-pointer"
          >
            <span className="font-medium" style={{ color: "var(--orion-text)" }}>
              Sync &amp; Audit Activity ({audits.length + syncEvents.length} events)
            </span>
            <span className="inline-flex items-center gap-1 text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
              {openPanels.activity ? "Hide" : "Open"}
              {openPanels.activity ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          </button>

          {openPanels.activity && (
            <div className="p-4 pt-3 border-t border-white/5 space-y-3">
              {syncEvents.length === 0 && audits.length === 0 ? (
                <p className="text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                  No memory synchronization activity recorded yet.
                </p>
              ) : (
                <div className="space-y-2 max-h-72 overflow-y-auto">
                  {audits.map((aud) => (
                    <div
                      key={aud.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs"
                      style={{ backgroundColor: "var(--orion-input)" }}
                    >
                      <div>
                        <span className="font-medium" style={{ color: "var(--orion-text)" }}>
                          {formatAuditOperation(aud.operation, aud.status)}
                        </span>
                        <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                          {aud.scope} · {aud.detail || aud.operation} · {formatTime(aud.created_at)}
                        </div>
                      </div>
                      <span className="rounded px-2 py-0.5 font-mono text-[11px] bg-white/5" style={{ color: "var(--orion-text-secondary)" }}>
                        {aud.status}
                      </span>
                    </div>
                  ))}
                  {syncEvents.map((ev) => (
                    <div
                      key={ev.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-2 text-xs"
                      style={{ backgroundColor: "var(--orion-input)" }}
                    >
                      <div>
                        <span className="font-medium" style={{ color: "var(--orion-text)" }}>
                          {ev.title}
                        </span>
                        <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                          {ev.scope} · {ev.event_type} · Attempts: {ev.attempt_count}
                          {ev.last_error ? ` · ${ev.last_error}` : ""}
                        </div>
                      </div>
                      <span
                        className="rounded px-2 py-0.5 font-mono text-[11px]"
                        style={{
                          backgroundColor:
                            ev.status === "SYNCED"
                              ? "rgba(76, 175, 116, 0.14)"
                              : ev.status === "FAILED" || ev.status === "DEAD_LETTER"
                                ? "rgba(217, 107, 107, 0.16)"
                                : "rgba(230, 162, 60, 0.14)",
                          color:
                            ev.status === "SYNCED"
                              ? "#4CAF74"
                              : ev.status === "FAILED" || ev.status === "DEAD_LETTER"
                                ? "#D96B6B"
                                : "#E6A23C",
                        }}
                      >
                        {ev.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </SettingsSection>

      {/* Memory Source Detail Modal */}
      {detailModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div
            className="w-full max-w-lg rounded-xl p-5 space-y-3"
            style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
          >
            <div className="flex items-center justify-between">
              <h4 className="text-sm font-semibold" style={{ color: "var(--orion-text)" }}>
                Memory Detail #{detailModal.memory.id} ({detailModal.memory.scope})
              </h4>
              <button
                type="button"
                onClick={() => setDetailModal(null)}
                className="text-xs cursor-pointer"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Close
              </button>
            </div>
            <p className="text-xs whitespace-pre-wrap" style={{ color: "var(--orion-text)" }}>
              {detailModal.memory.text}
            </p>
            {detailModal.quote && (
              <div className="rounded-lg p-2.5 text-xs" style={{ backgroundColor: "var(--orion-input)", color: "var(--orion-text-secondary)" }}>
                Source Quote: {detailModal.quote}
              </div>
            )}
            {detailModal.history.length > 0 && (
              <div className="text-[11px]" style={{ color: "var(--orion-text-secondary)" }}>
                Correction history entries: {detailModal.history.length}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Confirmation Dialog for Destructive Space Wipe */}
      {deleteDialogScope && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
          <div
            className="w-full max-w-md rounded-xl p-5 space-y-4"
            style={{ backgroundColor: "var(--orion-surface)", border: "1px solid var(--orion-border)" }}
          >
            <div className="flex items-start gap-2.5 text-red-400">
              <AlertTriangle className="h-5 w-5 shrink-0 mt-0.5" />
              <div>
                <h4 className="text-sm font-semibold">
                  Delete {SCOPE_LABELS[deleteDialogScope]}
                </h4>
                <p className="text-xs mt-1" style={{ color: "var(--orion-text-secondary)" }}>
                  This permanently erases the remote Geniffy memory space for this scope and cannot be undone.
                  Type <span className="font-mono font-semibold text-red-300">{CONFIRM_STRINGS[deleteDialogScope]}</span> to confirm.
                </p>
              </div>
            </div>
            <input
              type="text"
              value={deleteConfirmText}
              onChange={(e) => setDeleteConfirmText(e.target.value)}
              placeholder={CONFIRM_STRINGS[deleteDialogScope]}
              className="w-full rounded-lg px-3 py-2 text-xs font-mono focus:outline-none"
              style={{
                backgroundColor: "var(--orion-input)",
                color: "var(--orion-text)",
                border: "1px solid var(--orion-border)",
              }}
            />
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleteDialogScope(null)}
                className="rounded-lg px-3 py-1.5 text-xs cursor-pointer"
                style={{ color: "var(--orion-text-secondary)" }}
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={
                  busyAction === "wipe" ||
                  deleteConfirmText.trim() !== CONFIRM_STRINGS[deleteDialogScope]
                }
                onClick={() => void handleConfirmWipe()}
                className="rounded-lg px-3.5 py-1.5 text-xs font-semibold bg-red-600 text-white disabled:opacity-40 cursor-pointer"
              >
                {busyAction === "wipe" ? "Deleting..." : "Confirm Permanent Delete"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
