"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowDown,
  ArrowUpRight,
  Brain,
  FolderGit2,
  GitCompare,
  GitPullRequest,
  RefreshCw,
  ShieldCheck,
  SquarePen,
  Wrench,
} from "lucide-react";
import { api } from "../lib/api-client";
import { ScheduleTaskPanel } from "../components/chat/ScheduleTaskPanel";
import {
  MessageRecord,
  ProviderInfo,
  RepositorySummary,
  SessionHandoffPreview,
  SessionSummary,
} from "../types/contracts";
import { useSettingsTheme } from "../components/theme/ThemeProvider";
import { ChatComposer, AttachedContextFile } from "../components/chat/ChatComposer";
import { ConversationMessage } from "../components/chat/ConversationMessage";
import { ConversationRail } from "../components/chat/ConversationRail";
import { LiveActivity } from "../components/chat/LiveActivity";
import { toPayload } from "../lib/images";
import type { ImageAttachment } from "../lib/images";
import { ChangesPanel } from "../components/chat/ChangesPanel";

function readStoredActiveRepoId(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage?.getItem("orion_active_repo_id") || null;
  } catch {
    return null;
  }
}

function OrionHomeContent() {
  const searchParams = useSearchParams();
  const sessionQueryId = searchParams.get("session");
  const { preferences } = useSettingsTheme();
  const [prompt, setPrompt] = useState("");
  const [chosenModel, setModel] = useState<string | null>(null);
  const [chosenRepo, setSelectedRepo] = useState<string | null>(() => readStoredActiveRepoId());
  const [repos, setRepos] = useState<RepositorySummary[]>([]);
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const validChosenRepo =
    chosenRepo && (repos.length === 0 || repos.some((r) => r.id === chosenRepo))
      ? chosenRepo
      : null;
  const validDefaultRepo =
    preferences?.general.default_repo_id &&
    (repos.length === 0 || repos.some((r) => r.id === preferences.general.default_repo_id))
      ? preferences.general.default_repo_id
      : null;
  const selectedRepo = validChosenRepo ?? validDefaultRepo ?? repos[0]?.id ?? "";
  const configured = providers.find((provider) => provider.has_api_key && provider.models.length);
  const model =
    chosenModel ||
    preferences?.personalization.default_model ||
    (configured ? `${configured.name}:${configured.models[0]}` : "gemini:gemini-3.8-flash");

  const [submitting, setSubmitting] = useState(false);
  const [sendingMessage, setSendingMessage] = useState(false);
  const [pendingStartedAt, setPendingStartedAt] = useState<number | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [showContextPopover, setShowContextPopover] = useState(false);
  const [automationOpen, setAutomationOpen] = useState(false);
  const [automationActive, setAutomationActive] = useState(false);

  // Active conversation state
  const [currentSessionId, setCurrentSessionId] = useState<string | null>(null);
  const currentSessionIdRef = useRef<string | null>(null);
  useEffect(() => {
    currentSessionIdRef.current = currentSessionId;
  }, [currentSessionId]);
  const selectedRepoIdRef = useRef<string | null>(null);
  useEffect(() => {
    selectedRepoIdRef.current = selectedRepo;
  }, [selectedRepo]);
  const [currentSession, setCurrentSession] = useState<SessionSummary | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const [handingOff, setHandingOff] = useState(false);
  const [handoffPreview, setHandoffPreview] = useState<{
    sessionId: string;
    geniffySynced: boolean;
    syncError?: string | null;
    preview: SessionHandoffPreview;
  } | null>(null);
  const sessionLoadVersion = useRef(0);
  const [messages, setMessages] = useState<MessageRecord[]>([]);

  // Git diff side panel: closed until the user asks for it. It belongs to the conversation it
  // was opened for, so switching conversations hides it without any extra state syncing.
  const [pendingSessionId, setPendingSessionId] = useState<string | null>(null);
  const [changesFor, setChangesFor] = useState<string | null>(null);
  const [changesFocus, setChangesFocus] = useState<{ path: string | null; token: number }>({ path: null, token: 0 });
  const showChanges = Boolean(currentSessionId) && changesFor === currentSessionId;
  const liveSessionId = currentSessionId ?? pendingSessionId;
  const changesRefreshKey = `${messages.length}:${messages[messages.length - 1]?.id ?? ""}`;
  const openChanges = (path?: string) => {
    setChangesFocus((prev) => ({ path: path ?? null, token: prev.token + 1 }));
    setChangesFor(currentSessionId);
  };

  // Scroll tracking (auto-scroll only when near bottom)
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const contextPopoverRef = useRef<HTMLDivElement>(null);
  const isNearBottomRef = useRef(true);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);

  const activeRepoId = currentSession ? currentSession.repo_id || "" : selectedRepo;
  const activeRepository = repos.find((repo) => repo.id === activeRepoId);

  // Load repositories and providers
  useEffect(() => {
    let active = true;
    void Promise.all([
      api.listRepos().catch(() => []),
      api.listProviders().catch(() => []),
    ]).then(([reposList, provsList]) => {
      if (!active) return;
      setRepos(reposList);
      setProviders(provsList);
    });
    return () => {
      active = false;
    };
  }, []);

  // Dismiss context popover on outside click / Escape
  useEffect(() => {
    if (!showContextPopover) return;
    const onDown = (e: MouseEvent) => {
      if (contextPopoverRef.current && !contextPopoverRef.current.contains(e.target as Node)) {
        setShowContextPopover(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowContextPopover(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [showContextPopover]);

  const resetActiveConversation = useCallback(() => {
    sessionLoadVersion.current += 1;
    setLoadingSession(false);
    currentSessionIdRef.current = null;
    setPendingSessionId(null);
    setCurrentSessionId(null);
    setCurrentSession(null);
    setMessages([]);
    setError(null);
    setHandoffPreview(null);
    setChangesFor(null);
    setAutomationOpen(false);
    setAutomationActive(false);
  }, []);

  // Repository changes from other surfaces (for example Monitoring settings or another tab)
  // must never mutate an open conversation: changing repo always starts a fresh chat.
  const applyExternalRepoChange = useCallback((nextRepoId: string | null) => {
    const normalized = nextRepoId || "";
    if (normalized === (selectedRepoIdRef.current || "")) {
      return;
    }
    if (currentSessionIdRef.current) {
      resetActiveConversation();
      if (typeof window !== "undefined") {
        window.history.pushState(null, "", "/");
      }
    }
    selectedRepoIdRef.current = normalized || null;
    setSelectedRepo(normalized || null);
  }, [resetActiveConversation]);

  async function loadSession(id: string) {
    const version = ++sessionLoadVersion.current;
    setLoadingSession(true);
    setCurrentSession(null);
    setMessages([]);
    setAutomationOpen(false);
    setAutomationActive(false);
    try {
      setCurrentSessionId(id);
      currentSessionIdRef.current = id;
      const [sess, msgs] = await Promise.all([api.getSession(id), api.listMessages(id)]);
      if (version !== sessionLoadVersion.current) return;
      setCurrentSession(sess);
      const sessionRepoId = sess.repo_id || "";
      selectedRepoIdRef.current = sessionRepoId || null;
      setSelectedRepo(sessionRepoId);
      if (typeof window !== "undefined") {
        try {
          if (sessionRepoId) {
            window.localStorage?.setItem("orion_active_repo_id", sessionRepoId);
          } else {
            window.localStorage?.removeItem("orion_active_repo_id");
          }
        } catch {
          // Ignore storage errors
        }
      }
      setMessages(msgs);
      if (sess.model) {
        setModel(sess.model);
      }
      isNearBottomRef.current = true;
      setShowJumpToLatest(false);
    } catch (err) {
      if (version === sessionLoadVersion.current) {
        setError(err instanceof Error ? err.message : "Failed to load session");
      }
    } finally {
      if (version === sessionLoadVersion.current) setLoadingSession(false);
    }
  }

  async function handleHandoffToFreshChat() {
    if (!currentSessionId || handingOff || submitting || sendingMessage) return;
    setHandingOff(true);
    setError(null);
    try {
      const res = await api.handoffSession(currentSessionId);
      setHandoffPreview({
        sessionId: res.session.id,
        geniffySynced: res.geniffy_synced,
        syncError: res.sync_error,
        preview: res.handoff_preview,
      });
      setCurrentSessionId(res.session.id);
      setCurrentSession(res.session);
      setMessages([]);
      setChangesFor(null);
      setPrompt("");
      setAutomationOpen(false);
      setAutomationActive(false);
      if (res.session.repo_id) {
        selectedRepoIdRef.current = res.session.repo_id;
        setSelectedRepo(res.session.repo_id);
        try {
          window.localStorage?.setItem("orion_active_repo_id", res.session.repo_id);
        } catch {
          // Ignore storage errors
        }
      }
      if (typeof window !== "undefined") {
        window.history.pushState(null, "", `/?session=${encodeURIComponent(res.session.id)}`);
        window.dispatchEvent(new CustomEvent("orion:session-created", { detail: res.session }));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create Geniffy handoff.");
    } finally {
      setHandingOff(false);
    }
  }

  // Sync session with ?session=...
  useEffect(() => {
    if (sessionQueryId) {
      const frame = requestAnimationFrame(() => {
        void loadSession(sessionQueryId);
      });
      return () => cancelAnimationFrame(frame);
    }
    const frame = requestAnimationFrame(() => {
      sessionLoadVersion.current += 1;
      setLoadingSession(false);
      setCurrentSessionId(null);
      setCurrentSession(null);
      setMessages([]);
      setAutomationOpen(false);
      setAutomationActive(false);
      const stored = readStoredActiveRepoId();
      if (stored) {
        selectedRepoIdRef.current = stored;
        setSelectedRepo(stored);
      } else {
        selectedRepoIdRef.current = null;
        setSelectedRepo(null);
      }
    });
    return () => cancelAnimationFrame(frame);
  }, [sessionQueryId]);

  // Global sidebar & desktop menu events
  useEffect(() => {
    const handleNewTaskEvent = () => {
      sessionLoadVersion.current += 1;
      setLoadingSession(false);
      setCurrentSessionId(null);
      setCurrentSession(null);
      setMessages([]);
      setPrompt("");
      setError(null);
      setAutomationOpen(false);
      setAutomationActive(false);
      const stored = readStoredActiveRepoId();
      selectedRepoIdRef.current = stored;
      setSelectedRepo(stored);
      if (typeof window !== "undefined") {
        window.history.pushState(null, "", "/");
      }
    };

    const handleSessionSelectedEvent = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId: string }>;
      if (custom.detail?.sessionId) {
        void loadSession(custom.detail.sessionId);
      }
    };

    const handleActiveRepoChanged = (e: Event) => {
      const custom = e as CustomEvent<{ repoId?: string | null }>;
      applyExternalRepoChange(custom.detail?.repoId || null);
    };

    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === "orion_active_repo_id") {
        applyExternalRepoChange(e.newValue || null);
      }
    };

    const handleSessionUpdated = (e: Event) => {
      const custom = e as CustomEvent<{ sessionId?: string }>;
      if (custom.detail?.sessionId && custom.detail.sessionId === currentSessionIdRef.current) {
        void loadSession(custom.detail.sessionId);
      }
    };

    window.addEventListener("orion:new-task", handleNewTaskEvent);
    window.addEventListener("orion:session-selected", handleSessionSelectedEvent);
    window.addEventListener("orion:session-updated", handleSessionUpdated);
    window.addEventListener("orion:active-repo-changed", handleActiveRepoChanged);
    window.addEventListener("storage", handleStorageChange);
    return () => {
      window.removeEventListener("orion:new-task", handleNewTaskEvent);
      window.removeEventListener("orion:session-selected", handleSessionSelectedEvent);
      window.removeEventListener("orion:session-updated", handleSessionUpdated);
      window.removeEventListener("orion:active-repo-changed", handleActiveRepoChanged);
      window.removeEventListener("storage", handleStorageChange);
    };
  }, [applyExternalRepoChange]);

  // Live elapsed counter while waiting for a new or follow-up response
  useEffect(() => {
    if (pendingStartedAt === null) {
      return;
    }
    const interval = window.setInterval(() => {
      setElapsedSeconds(Math.max(0, Math.floor((Date.now() - pendingStartedAt) / 1000)));
    }, 250);
    return () => {
      window.clearInterval(interval);
    };
  }, [pendingStartedAt]);

  // Preserve reading position when scrolled up; auto-scroll only when near bottom
  useEffect(() => {
    if (isNearBottomRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, sendingMessage]);

  const handleThreadScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distanceFromBottom < 80;
    isNearBottomRef.current = nearBottom;
    setShowJumpToLatest(!nearBottom && messages.length > 0);
  };

  function selectRepository(repoId: string) {
    if (submitting || sendingMessage || loadingSession || repoId === activeRepoId) return;
    const shouldConfirm = preferences?.general.confirm_destructive ?? true;
    if (
      currentSessionId &&
      shouldConfirm &&
      !window.confirm(
        "Changing the repository requires a new chat. Start a new conversation with this repository? The current conversation stays bound to its original repository."
      )
    ) {
      return;
    }
    resetActiveConversation();
    selectedRepoIdRef.current = repoId || null;
    setSelectedRepo(repoId);
    if (typeof window !== "undefined") {
      try {
        if (repoId) {
          window.localStorage?.setItem("orion_active_repo_id", repoId);
        } else {
          window.localStorage?.removeItem("orion_active_repo_id");
        }
        window.dispatchEvent?.(
          new CustomEvent("orion:active-repo-changed", { detail: { repoId } }),
        );
      } catch {
        // Ignore storage errors
      }
    }
    window.history.pushState(null, "", "/");
  }

  async function handleSelectModel(fullVal: string) {
    if (!fullVal) return;
    setModel(fullVal);
    if (!currentSessionId) return;
    setCurrentSession((prev) => (prev ? { ...prev, model: fullVal } : prev));
    try {
      const updated = await api.updateSession(currentSessionId, { model: fullVal });
      setCurrentSession(updated);
      if (updated.model) {
        setModel(updated.model);
      }
    } catch {
      // The selected model is still sent with the next message; don't block selection.
    }
  }

  const handleSendMessage = async (
    customPrompt?: string,
    attachments: AttachedContextFile[] = [],
    images: ImageAttachment[] = [],
  ) => {
    let textToSubmit = (customPrompt ?? prompt).trim();
    if (attachments.length > 0) {
      const snippetBlock = attachments
        .map((a) => `\n\n--- Attached snippet: ${a.name} ---\n\`\`\`\n${a.content}\n\`\`\``)
        .join("");
      textToSubmit = `${textToSubmit}${snippetBlock}`.trim();
    }
    if (
      (!textToSubmit && images.length === 0) ||
      submitting ||
      sendingMessage ||
      loadingSession ||
      (currentSessionId && !currentSession)
    ) {
      return;
    }

    try {
      setError(null);
      isNearBottomRef.current = true;
      setShowJumpToLatest(false);

      if (!currentSessionId) {
        if (selectedRepo && !activeRepository) {
          throw new Error("The selected repository is no longer available. Select an authorized repository.");
        }
        const startedAt = Date.now();
        const optimisticUserMsg: MessageRecord = {
          id: `temp-user-${startedAt}`,
          session_id: "pending",
          role: "user",
          content: textToSubmit,
          attachments: optimisticImages(images),
          created_at: new Date(startedAt).toISOString(),
        };
        const clientSessionId =
          typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
            ? crypto.randomUUID()
            : `temp-session-${startedAt}`;
        setPendingSessionId(clientSessionId);
        setMessages([optimisticUserMsg]);
        if (!customPrompt) setPrompt("");
        setElapsedSeconds(0);
        setPendingStartedAt(startedAt);
        setSubmitting(true);

        // Immediately show the new chat in the sidebar before the backend/AI call finishes.
        if (typeof window !== "undefined") {
          const optimisticTitle = textToSubmit.trim().replace(/\s+/g, " ").slice(0, 60) || "New chat";
          const nowIso = new Date(startedAt).toISOString();
          window.dispatchEvent(
            new CustomEvent("orion:session-created", {
              detail: {
                id: clientSessionId,
                workspace_id: activeRepository?.workspace_id || "",
                repo_id: selectedRepo || null,
                title: optimisticTitle,
                status: "active",
                mode: "interactive",
                model,
                created_at: nowIso,
                updated_at: nowIso,
                optimistic: true,
              },
            }),
          );
          window.dispatchEvent(
            new CustomEvent("orion:session-selected", { detail: { sessionId: clientSessionId } }),
          );
        }

        // ORION names the chat from its content; do not send a copy of the first message.
        let session: Awaited<ReturnType<typeof api.createSession>>;
        try {
          session = await api.createSession({
            repo_id: selectedRepo || null,
            workspace_id: activeRepository?.workspace_id,
            model,
            mode: "interactive",
            permission_profile: "standard",
            initial_prompt: textToSubmit || undefined,
            initial_attachments: images.length ? toPayload(images) : undefined,
            session_id: clientSessionId.startsWith("temp-session-") ? undefined : clientSessionId,
          });
        } catch (err) {
          if (typeof window !== "undefined") {
            window.dispatchEvent(
              new CustomEvent("orion:session-create-failed", { detail: { id: clientSessionId } }),
            );
          }
          throw err;
        }

        setCurrentSessionId(session.id);
        setCurrentSession(session);
        const initialMsgs = await api.listMessages(session.id);
        const elapsedMs = Date.now() - startedAt;
        setMessages(
          initialMsgs.map((item, idx) =>
            idx === initialMsgs.length - 1 &&
            item.role === "assistant" &&
            typeof item.verification_json?.duration_ms !== "number"
              ? {
                  ...item,
                  verification_json: {
                    ...(item.verification_json || {}),
                    duration_ms: elapsedMs,
                  },
                }
              : item,
          ),
        );

        if (typeof window !== "undefined") {
          if (session.id !== clientSessionId) {
            window.dispatchEvent(
              new CustomEvent("orion:session-create-failed", { detail: { id: clientSessionId } }),
            );
          }
          window.history.pushState(null, "", `/?session=${session.id}`);
          window.dispatchEvent(new CustomEvent("orion:session-created", { detail: session }));
          window.dispatchEvent(new CustomEvent("orion:session-selected", { detail: { sessionId: session.id } }));
        }
        setPendingStartedAt(null);
        setPendingSessionId(null);
        setSubmitting(false);
        window.setTimeout(() => {
          window.dispatchEvent(new CustomEvent("orion:sessions-changed"));
        }, 6000);
      } else {
        const startedAt = Date.now();
        const optimisticUserMsg: MessageRecord = {
          id: `temp-${startedAt}`,
          session_id: currentSessionId,
          role: "user",
          content: textToSubmit,
          attachments: optimisticImages(images),
          created_at: new Date(startedAt).toISOString(),
        };
        setMessages((prev) => [...prev, optimisticUserMsg]);
        if (!customPrompt) setPrompt("");
        setElapsedSeconds(0);
        setPendingStartedAt(startedAt);
        setSendingMessage(true);

        await api.postMessage(currentSessionId, textToSubmit, "user", model, images.length ? toPayload(images) : undefined);
        const updatedMsgs = await api.listMessages(currentSessionId);
        const elapsedMs = Date.now() - startedAt;
        setMessages(
          updatedMsgs.map((item, idx) =>
            idx === updatedMsgs.length - 1 &&
            item.role === "assistant" &&
            typeof item.verification_json?.duration_ms !== "number"
              ? {
                  ...item,
                  verification_json: {
                    ...(item.verification_json || {}),
                    duration_ms: elapsedMs,
                  },
                }
              : item,
          ),
        );
        setPendingStartedAt(null);
        setPendingSessionId(null);
        setSendingMessage(false);
        // The API names the chat right after the reply, so refresh the list again soon.
        window.setTimeout(() => {
          window.dispatchEvent(new CustomEvent("orion:sessions-changed"));
        }, 6000);
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to process request");
      if (!currentSessionId) {
        setMessages([]);
        if (!customPrompt) setPrompt(textToSubmit);
      }
      setPendingStartedAt(null);
        setPendingSessionId(null);
      setSubmitting(false);
      setSendingMessage(false);
    }
  };

  const handleResetToNew = () => {
    resetActiveConversation();
    setPrompt("");
    if (typeof window !== "undefined") {
      window.history.pushState(null, "", "/");
      window.dispatchEvent(new CustomEvent("orion:new-task"));
    }
  };

  const suggestions = [
    {
      icon: Wrench,
      text: "Explain how ORION autonomous pipeline works",
      prompt: "Explain how the ORION multi-agent architecture and verification loops work.",
    },
    {
      icon: ShieldCheck,
      text: "Audit workspace security and guardrail policies",
      prompt: "Audit the current workspace security posture and list active R0-R4 policies.",
    },
    {
      icon: GitPullRequest,
      text: "Help me write a specification for a new autonomous task",
      prompt: "Help me draft a specification and execution plan for a new autonomous coding task.",
    },
  ];

  const getModelDisplayLabel = () => {
    const parts = model.split(":");
    const modelName = parts[1] || "";
    if (!modelName) return "Auto";
    const short = modelName.split("/").pop() || modelName;
    return short.length > 20 ? `${short.slice(0, 18)}…` : short;
  };

  const hasConversation = Boolean(messages.length > 0 && (currentSessionId || submitting));
  const thinkingStageLabel =
    elapsedSeconds < 2
      ? "Connecting to workspace…"
      : elapsedSeconds < 6
        ? activeRepoId
          ? "Inspecting repository & running checks…"
          : "Reviewing workspace context…"
        : "Analyzing results & preparing answer…";

  return (
    <div className="flex-1 flex h-full min-w-0 overflow-hidden">
    <div
      className="flex-1 flex flex-col h-full min-w-0 overflow-hidden"
      style={{
        backgroundColor: "var(--orion-bg)",
        color: "var(--orion-text)",
      }}
    >
      {/* Minimal Content Header (50px; borderless on clean Home hero) */}
      <header
        className={`flex h-[50px] shrink-0 items-center justify-between gap-4 px-5 z-20 ${
          hasConversation ? "border-b" : ""
        }`}
        style={{
          backgroundColor: "var(--orion-bg)",
          borderColor: "var(--orion-border)",
        }}
      >
        {/* Left: Active session title + subtle New Chat trigger when inside a conversation */}
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          {currentSessionId && (
            <>
              <button
                type="button"
                onClick={handleResetToNew}
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer focus:outline-none focus-visible:ring-2"
                style={{ color: "var(--orion-text-secondary)" }}
                title="New conversation"
                aria-label="New conversation"
              >
                <SquarePen className="h-4 w-4" />
              </button>
              <span className="truncate text-[14px] font-medium" style={{ color: "var(--orion-text)" }}>
                {loadingSession ? "Loading conversation…" : currentSession?.title || "Conversation"}
              </span>
            </>
          )}
        </div>

        {/* Right: Concise Repository Context Popover & Refresh when in session */}
        <div className="flex min-w-0 flex-1 items-center justify-end gap-1.5">
          {currentSessionId && (
            <>
              <div ref={contextPopoverRef} className="relative">
                <button
                  type="button"
                  onClick={() => setShowContextPopover((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                  style={{
                    backgroundColor: "var(--orion-surface)",
                    borderColor: "var(--orion-border)",
                    color: "var(--orion-text-secondary)",
                  }}
                  title="Inspect active repository and commit binding"
                >
                  <FolderGit2 className="h-3.5 w-3.5 shrink-0" />
                  <span className="max-w-[140px] truncate" style={{ color: "var(--orion-text)" }}>
                    {activeRepository?.full_name || currentSession?.repo_id || "No repository"}
                  </span>
                </button>

                {showContextPopover && (
                  <div
                    className="absolute right-0 top-full mt-1.5 w-72 rounded-xl border p-3.5 text-[12.5px] shadow-2xl z-50 space-y-2"
                    style={{
                      backgroundColor: "var(--orion-surface)",
                      borderColor: "var(--orion-border)",
                      color: "var(--orion-text)",
                    }}
                  >
                    <div className="font-semibold text-[13px]">Bound Repository Context</div>
                    <div className="space-y-1 text-[12px]" style={{ color: "var(--orion-text-secondary)" }}>
                      <div className="flex justify-between gap-2">
                        <span>Repository</span>
                        <span className="truncate font-medium" style={{ color: "var(--orion-text)" }}>
                          {activeRepository?.full_name || currentSession?.repo_id || "None"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span>Branch</span>
                        <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                          {activeRepository?.default_branch || "—"}
                        </span>
                      </div>
                      <div className="flex justify-between gap-2">
                        <span>Pinned SHA</span>
                        <span className="font-mono" style={{ color: "var(--orion-text)" }}>
                          {currentSession?.pinned_commit_sha
                            ? currentSession.pinned_commit_sha.slice(0, 12)
                            : "Unpinned"}
                        </span>
                      </div>
                    </div>
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={() => void handleHandoffToFreshChat()}
                disabled={handingOff || messages.length === 0 || submitting || sendingMessage}
                className="inline-flex shrink-0 items-center whitespace-nowrap gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer disabled:opacity-45"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text-secondary)",
                }}
                title="Save summary to Geniffy and continue in a clean fresh chat"
              >
                {handingOff ? (
                  <RefreshCw className="h-3.5 w-3.5 shrink-0 animate-spin" style={{ color: "var(--orion-accent)" }} />
                ) : (
                  <ArrowUpRight className="h-3.5 w-3.5 shrink-0" style={{ color: "var(--orion-accent)" }} />
                )}
                <span>{handingOff ? "Handing off…" : "Continue Fresh"}</span>
              </button>

              <button
                type="button"
                onClick={() => (showChanges ? setChangesFor(null) : openChanges())}
                aria-pressed={showChanges}
                className="inline-flex shrink-0 items-center whitespace-nowrap gap-1.5 rounded-lg border px-2.5 py-1 text-[12px] transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{
                  backgroundColor: showChanges ? "var(--orion-surface-hover)" : "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: showChanges ? "var(--orion-text)" : "var(--orion-text-secondary)",
                }}
                title={showChanges ? "Hide git diff" : "Show git diff"}
              >
                <GitCompare className="h-3.5 w-3.5 shrink-0" />
                <span>Git diff</span>
              </button>

              <button
                type="button"
                onClick={() => loadSession(currentSessionId)}
                className="flex h-8 w-8 items-center justify-center rounded-lg transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{ color: "var(--orion-text-secondary)" }}
                title="Refresh conversation"
                aria-label="Refresh conversation"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            </>
          )}
        </div>
      </header>

      {/* Main Content Body */}
      {hasConversation ? (
        <div className="relative flex-1 flex flex-col min-h-0 overflow-hidden">
          <div
            ref={scrollContainerRef}
            onScroll={handleThreadScroll}
            className="flex-1 overflow-y-auto px-4 sm:px-6 py-7 w-full"
          >
            <div
              className="mx-auto w-full space-y-7"
              style={{ maxWidth: "var(--orion-chat-max-w)" }}
            >
              {currentSession?.parent_session_id && (
                <div className="space-y-3 pt-1">
                  <div className="flex items-center gap-3 text-xs" style={{ color: "var(--orion-text-secondary)" }}>
                    <div className="h-px flex-1" style={{ backgroundColor: "var(--orion-border)" }} />
                    <button
                      type="button"
                      onClick={() => void loadSession(currentSession.parent_session_id!)}
                      className="inline-flex items-center gap-1.5 transition hover:opacity-85 cursor-pointer"
                      title="Open previous conversation"
                    >
                      <ArrowUpRight className="h-3.5 w-3.5 shrink-0" />
                      <span>Continued from</span>
                      <span
                        className="underline underline-offset-2 font-medium"
                        style={{ color: "var(--orion-accent)" }}
                      >
                        {currentSession.parent_session_title || "your past chat"}
                      </span>
                    </button>
                    <div className="h-px flex-1" style={{ backgroundColor: "var(--orion-border)" }} />
                  </div>

                  {messages.length === 0 && (
                    <div
                      className="rounded-xl border px-4 py-3 text-xs space-y-2"
                      style={{
                        backgroundColor: "var(--orion-surface)",
                        borderColor: "var(--orion-border)",
                        color: "var(--orion-text-secondary)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 font-medium" style={{ color: "var(--orion-text)" }}>
                          <Brain className="h-3.5 w-3.5" style={{ color: "var(--orion-accent)" }} />
                          <span>
                            {currentSession.handoff_source_id || handoffPreview?.geniffySynced
                              ? "Geniffy handoff context ready for this fresh chat"
                              : "Fresh continuation started (Geniffy sync queued)"}
                          </span>
                        </span>
                        {currentSession.handoff_source_id && (
                          <span className="font-mono text-[10px] opacity-80">
                            Source: {currentSession.handoff_source_id.slice(0, 10)}
                          </span>
                        )}
                      </div>
                      {handoffPreview?.sessionId === currentSession.id && (
                        <div className="space-y-1 text-[11.5px] leading-relaxed">
                          <div>
                            <strong style={{ color: "var(--orion-text)" }}>Next:</strong> {handoffPreview.preview.next_steps}
                          </div>
                          {handoffPreview.syncError && (
                            <div className="text-amber-300">{handoffPreview.syncError}</div>
                          )}
                        </div>
                      )}
                      {!(handoffPreview?.sessionId === currentSession.id) && (
                        <div>
                          Ask your next question below — ORION will retrieve the handoff from Geniffy without reloading old conversation noise.
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {messages.map((m) => (
                <div key={m.id} data-message-id={m.id}>
                <ConversationMessage
                  message={m}
                  timestampFormat={preferences?.general.timestamp_format}
                  onShowDiff={openChanges}
                  model={model}
                  onMessageUpdated={(updated) =>
                    setMessages((prev) => prev.map((item) => (item.id === updated.id ? updated : item)))
                  }
                  onMessageAppended={(reply) =>
                    setMessages((prev) => (prev.some((item) => item.id === reply.id) ? prev : [...prev, reply]))
                  }
                />
                </div>
              ))}

              {(submitting || sendingMessage) && (
                <LiveActivity
                  key={liveSessionId ?? "pending"}
                  sessionId={liveSessionId}
                  startedAt={pendingStartedAt}
                  elapsedSeconds={elapsedSeconds}
                  fallbackLabel={thinkingStageLabel}
                />
              )}

              <div ref={messagesEndRef} />
            </div>
          </div>

          <ConversationRail messages={messages} containerRef={scrollContainerRef} />

          {showJumpToLatest && (
            <div className="pointer-events-none absolute bottom-32 left-0 right-0 flex justify-center z-20">
              <button
                type="button"
                onClick={() => {
                  isNearBottomRef.current = true;
                  setShowJumpToLatest(false);
                  messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
                }}
                className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-medium shadow-md transition hover:bg-[var(--orion-surface-hover)] cursor-pointer"
                style={{
                  backgroundColor: "var(--orion-surface)",
                  borderColor: "var(--orion-border)",
                  color: "var(--orion-text)",
                }}
              >
                <ArrowDown className="h-3.5 w-3.5" />
                <span>Jump to latest</span>
              </button>
            </div>
          )}

          <div
            className="w-full flex flex-col items-center px-4 sm:px-6 pb-3.5 pt-2 shrink-0"
            style={{ backgroundColor: "var(--orion-bg)" }}
          >
            {error && (
              <div
                className="mb-2.5 text-[12.5px] text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3.5 py-2 rounded-xl w-full text-center"
                style={{ maxWidth: "var(--orion-chat-max-w)" }}
              >
                {error}
              </div>
            )}
            <ScheduleTaskPanel
              key={currentSessionId ?? "no-session"}
              sessionId={currentSessionId}
              repoId={activeRepoId || null}
              defaultPrompt={
                [...messages].reverse().find((m) => m.role === "user")?.content || prompt
              }
              open={automationOpen}
              onOpenChange={setAutomationOpen}
              onActiveChange={setAutomationActive}
            />
            <ChatComposer
              prompt={prompt}
              onPromptChange={setPrompt}
              onSend={(atts, imgs) => void handleSendMessage(undefined, atts, imgs)}
              disabled={submitting || loadingSession}
              sending={sendingMessage}
              isPinned
              repos={repos}
              activeRepoId={activeRepoId}
              activeRepository={activeRepository}
              sessionBound={Boolean(currentSessionId)}
              onSelectRepository={selectRepository}
              providers={providers}
              model={model}
              onSelectModel={(val) => void handleSelectModel(val)}
              modelDisplayLabel={getModelDisplayLabel()}
              automationOpen={automationOpen}
              automationActive={automationActive}
              onToggleAutomation={() => setAutomationOpen((value) => !value)}
            />
            <div className="text-[11.5px] text-center pt-2" style={{ color: "var(--orion-text-secondary)" }}>
              ORION may produce bugs or unintended patches. Verify code changes before merging.
            </div>
          </div>
        </div>
      ) : (
        /* Fresh Welcome Screen (balanced slightly above geometric center) */
        <div className="flex-1 flex flex-col px-4 sm:px-6 overflow-y-auto">
          <div className="flex-[0.8]" />

          <div className="mx-auto w-full flex flex-col items-center" style={{ maxWidth: "min(100%, 800px)" }}>
            <h1
              className="text-[30px] sm:text-[32px] font-medium tracking-[-0.02em] mb-6 text-center"
              style={{ color: "var(--orion-text)" }}
            >
              What shall we build?
            </h1>

            <ChatComposer
              prompt={prompt}
              onPromptChange={setPrompt}
              onSend={(atts, imgs) => void handleSendMessage(undefined, atts, imgs)}
              disabled={submitting || loadingSession}
              sending={sendingMessage}
              repos={repos}
              activeRepoId={activeRepoId}
              activeRepository={activeRepository}
              sessionBound={Boolean(currentSessionId)}
              onSelectRepository={selectRepository}
              providers={providers}
              model={model}
              onSelectModel={(val) => void handleSelectModel(val)}
              modelDisplayLabel={getModelDisplayLabel()}
            />

            {error && (
              <div className="mt-3 text-[12.5px] text-[#D96B6B] bg-[#D96B6B]/10 border border-[#D96B6B]/30 px-3.5 py-2 rounded-xl w-full text-center">
                {error}
              </div>
            )}

            <div className="w-full mt-6 flex flex-col space-y-2.5 pl-3">
              {suggestions.map((s, idx) => {
                const Icon = s.icon;
                return (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => void handleSendMessage(s.prompt)}
                    className="flex items-center gap-3 rounded-lg px-2 py-1.5 text-left text-[13.5px] transition hover:bg-[var(--orion-surface-hover)] hover:text-[var(--orion-text)] cursor-pointer w-fit focus:outline-none focus-visible:ring-2"
                    style={{ color: "var(--orion-text-secondary)" }}
                  >
                    <Icon className="h-4 w-4 shrink-0 opacity-75" strokeWidth={1.75} />
                    <span>{s.text}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex-[1.2]" />

          <div
            className="text-[11.5px] text-center pb-3.5 pt-2 shrink-0"
            style={{ color: "var(--orion-text-secondary)" }}
          >
            ORION may produce bugs or unintended patches. Verify code changes before merging.
          </div>
        </div>
      )}
    </div>
    {showChanges && currentSessionId && (
      <ChangesPanel
        sessionId={currentSessionId}
        refreshKey={changesRefreshKey}
        focusPath={changesFocus.path}
        focusToken={changesFocus.token}
        onClose={() => setChangesFor(null)}
      />
    )}
    </div>
  );
}

function optimisticImages(images: ImageAttachment[]): MessageRecord["attachments"] {
  return images.map((image) => ({
    id: `local-${image.id}`,
    name: image.name,
    mime_type: image.mimeType,
    size_bytes: image.sizeBytes,
    preview_url: image.previewUrl,
  }));
}

export default function OrionHomePage() {
  return (
    <Suspense
      fallback={
        <div
          className="flex-1 h-full w-full"
          style={{ backgroundColor: "var(--orion-bg)" }}
        />
      }
    >
      <OrionHomeContent />
    </Suspense>
  );
}
