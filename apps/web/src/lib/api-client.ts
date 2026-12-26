/**
 * ORION Typed API Client for Next.js web application (Deliverables P0-03, P4-01..P4-04).
 */

import {
  ApprovalRequest,
  CIRun,
  CurrentUser,
  FindingResponse,
  GitHubConnection,
  GitHubHealth,
  GitHubInstallation,
  HealthResponse,
  InstallationSetup,
  MessageRecord,
  RemediationProposalResponse,
  RepoPolicySpec,
  RepoSecurityOverview,
  RepositoryAutomation,
  RepositorySummary,
  ScanResponse,
  SecurityOverview,
  SessionChanges,
  SessionHandoffResponse,
  SessionSummary,
  TaskDetail,
  TaskSummary,
} from "../types/contracts";
import type {
  AccountProfile,
  AuditEventRecord,
  AuthSessionItem,
  CrossAgentDemoResult,
  DeviceRegistrationItem,
  ExportJobSummary,
  MemoryAuditItem,
  MemoryDetailRecord,
  MemoryInspectResponse,
  MemoryProjectIdentity,
  MemoryScope,
  MemoryScopeConfig,
  MemorySkillsResponse,
  MemoryStatusResponse,
  MemorySyncEventItem,
  MemoryTimelineResponse,
  MemoryUsageResponse,
  NotificationPreferencesData,
  NotificationsListResponse,
  PreferencesEnvelope,
  ShortcutsEnvelope,
  UsageSummary,
  UserPreferencesData,
  WorkspacePreferencesData,
} from "../types/settings";

import { getSupabaseAccessToken, setSupabaseAccessToken } from "./supabase";

export function resolveApiBaseUrl(): string {
  const envUrl = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (typeof window !== "undefined") {
    const cached = localStorage.getItem("orion_active_api_url");
    if (cached) {
      return cached.replace(/\/+$/, "");
    }
  }
  return (envUrl || "http://127.0.0.1:8000").replace(/\/+$/, "");
}

export const DEFAULT_API_BASE_URL = resolveApiBaseUrl();
import { AUTH_ME_PATH, AUTH_LOGOUT_PATH, GITHUB_HEALTH_PATH, GITHUB_SETUP_START_PATH, GITHUB_SETUP_IMPORT_PATH, GitHubSetupRequest, GitHubSetupResponse, GitHubImportRequest, GitHubImportResponse } from "../types/api-generated";

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export class OrionApiClient {
  private _baseUrl?: string;

  constructor(baseUrl?: string) {
    if (baseUrl) {
      this._baseUrl = baseUrl;
    }
  }

  get baseUrl(): string {
    return this._baseUrl || resolveApiBaseUrl();
  }

  set baseUrl(val: string) {
    this._baseUrl = val;
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem("orion_active_api_url", val);
      } catch {
        // Ignore localStorage quota or access errors
      }
    }
  }

  /** Drops a cached backend override and falls back to the configured default URL. */
  resetBaseUrl(): string {
    this._baseUrl = undefined;
    if (typeof window !== "undefined") {
      try {
        localStorage.removeItem("orion_active_api_url");
      } catch {
        // Ignore localStorage quota or access errors
      }
    }
    return this.baseUrl;
  }

  async startGitHubAppSetup(body: GitHubSetupRequest): Promise<GitHubSetupResponse> {
    const response = await this.fetchAuth(this.resolveUrl(GITHUB_SETUP_START_PATH), {
      method: "POST",
      body: JSON.stringify(body),
    });
    return response.json();
  }

  async importGitHubApp(body: GitHubImportRequest): Promise<GitHubImportResponse> {
    const response = await this.fetchAuth(this.resolveUrl(GITHUB_SETUP_IMPORT_PATH), {
      method: "POST", body: JSON.stringify(body),
    });
    return response.json();
  }

  async getHealth(): Promise<HealthResponse> {
    const res = await this.fetchAuth(this.resolveUrl("/health/live"));
    if (!res.ok) {
      throw new Error(`Health check failed with status ${res.status}`);
    }
    return res.json();
  }

  async listTasks(repoId?: string, status?: string): Promise<TaskSummary[]> {
    const url = this.resolveUrl("/api/v1/tasks", { repo_id: repoId, status });
    const res = await this.fetchAuth(url);
    if (!res.ok) {
      throw new Error(`Failed to list tasks: ${res.statusText}`);
    }
    return res.json();
  }

  async getTask(taskId: string): Promise<TaskDetail> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/tasks/${taskId}`));
    if (!res.ok) {
      throw new Error(`Failed to get task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async cancelTask(taskId: string): Promise<{ status: string; task_id: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/tasks/${taskId}/cancel`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to cancel task ${taskId}: ${res.statusText}`);
    }
    return res.json();
  }

  async listApprovals(): Promise<ApprovalRequest[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/approvals"));
    if (!res.ok) {
      throw new Error(`Failed to list approvals: ${res.statusText}`);
    }
    return res.json();
  }

  async decideApproval(
    approvalId: string,
    decision: "approved" | "rejected",
    reason?: string
  ): Promise<ApprovalRequest> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/approvals/${approvalId}/decision`), {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
    });
    if (!res.ok) {
      throw new Error(`Failed to submit approval decision: ${res.statusText}`);
    }
    return res.json();
  }

  async listRepos(workspaceId?: string): Promise<RepositorySummary[]> {
    const path = workspaceId && workspaceId !== "default-workspace"
      ? `/api/v1/workspaces/${workspaceId}/repos`
      : `/api/v1/repos`;
    const res = await this.fetchAuth(this.resolveUrl(path));
    if (!res.ok) {
      throw new Error(`Failed to list repositories: ${res.statusText}`);
    }
    return res.json();
  }

  async enableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/enable`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to enable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async disableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/disable`), {
      method: "POST",
    });
    if (!res.ok) {
      throw new Error(`Failed to disable repository: ${res.statusText}`);
    }
    return res.json();
  }

  async getRepoPolicy(repoId: string): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/policy`));
    if (!res.ok) {
      throw new Error(`Failed to get policy: ${res.statusText}`);
    }
    return res.json();
  }

  async updateRepoPolicy(repoId: string, policy: RepoPolicySpec): Promise<RepoPolicySpec> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/policy`), {
      method: "PUT",
      body: JSON.stringify(policy),
    });
    if (!res.ok) {
      throw new Error(`Failed to update policy: ${res.statusText}`);
    }
    return res.json();
  }

  getTaskEventsUrl(taskId: string): string {
    return this.resolveUrl(`/api/v1/tasks/${taskId}/events`, { follow: "true" });
  }

  private resolveUrl(path: string, params?: Record<string, string | undefined>): string {
    const base = this.baseUrl || (typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000");
    const full = path.startsWith("http://") || path.startsWith("https://")
      ? path
      : `${base.replace(/\/+$/, "")}/${path.replace(/^\/+/, "")}`;
    const url = new URL(full, typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000");
    if (params) {
      for (const [k, v] of Object.entries(params)) {
        if (v !== undefined && v !== null && v !== "") {
          url.searchParams.append(k, v);
        }
      }
    }
    return url.toString();
  }

  // --- Interactive Sessions & Workspace APIs ---

  private async fetchAuth(url: string, init?: RequestInit): Promise<Response> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> || {}),
    };

    if (!headers["Authorization"]) {
      const sbToken = getSupabaseAccessToken();
      const desktopToken =
        typeof localStorage !== "undefined"
          ? localStorage.getItem("orion_desktop_session_token")
          : null;
      const bearer = sbToken || desktopToken;
      if (bearer) {
        headers["Authorization"] = `Bearer ${bearer}`;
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
        headers["X-CSRF-Token"] = csrfToken;
      }
    }

    const opts: RequestInit = {
      ...init,
      credentials: "include",
      signal: init?.signal ?? AbortSignal.timeout(180000),
      headers,
    };
    let response: Response;
    try {
      response = await fetch(url, { ...opts, cache: "no-store" });
    } catch (err: unknown) {
      if (err instanceof Error) {
        const isTimeout =
          err.name === "TimeoutError" ||
          err.name === "AbortError" ||
          opts.signal?.aborted ||
          (err as { cause?: Error })?.cause?.name === "TimeoutError" ||
          (err as { cause?: Error })?.cause?.name === "AbortError";

        if (isTimeout) {
          throw new Error(
            "Request timed out waiting for AI model response. Please check model provider latency or select another model in the dropdown."
          );
        }

        if (err.name === "TypeError" || err.message.toLowerCase().includes("fetch")) {
          throw new Error(
            `Cannot connect to ORION API server at ${this.baseUrl}. Please verify the configured backend is running or update Backend Target Settings.`
          );
        }
      }
      throw err;
    }

    if (!response.ok) {
      const body = await response.clone().json().catch(() => null);
      const detail = body?.detail;
      const message = typeof detail === "string" ? detail
        : detail?.message ? `${detail.code || "API_ERROR"}: ${detail.message}${detail.github_status ? ` (GitHub HTTP ${detail.github_status})` : ""}`
        : `API request failed (HTTP ${response.status})`;
      throw new ApiError(message, response.status);
    }
    return response;
  }

  async listSessions(repoId?: string, search?: string): Promise<SessionSummary[]> {
    const url = this.resolveUrl("/api/v1/sessions", { repo_id: repoId, search });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to list sessions: ${res.statusText}`);
    return res.json();
  }

  async createSession(data: {
    title?: string;
    workspace_id?: string;
    repo_id?: string | null;
    model?: string;
    mode?: string;
    permission_profile?: string;
    initial_prompt?: string;
    initial_attachments?: import("./images").ImagePayload[];
    /** Chosen by the browser so live steps can be followed before the conversation exists. */
    session_id?: string;
  }): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/sessions"), {
      method: "POST",
      body: JSON.stringify(data),
    });
    if (!res.ok) await this.throwError(res, "Failed to create session");
    return res.json();
  }

  async searchSessions(query: string, limit = 20): Promise<import("../types/contracts").SessionSearchHit[]> {
    const url = this.resolveUrl("/api/v1/sessions/search", { q: query, limit: String(limit) });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to search conversations: ${res.statusText}`);
    return res.json();
  }

  async getChatSchedule(sessionId: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/schedule`));
    if (!res.ok) throw new Error(`Failed to load timer: ${res.statusText}`);
    return res.json();
  }

  async createChatSchedule(
    sessionId: string,
    data: {
      prompt: string;
      repeat: "daily" | "weekdays" | "weekly" | "monthly" | "on_push";
      time: string;
      timezone: string;
      automation_scope?:
        | Array<
            | "all"
            | "ci_cd"
            | "bugs"
            | "secrets"
            | "security_vulnerabilities"
            | "dependencies"
          >;
      min_severity?: "low" | "medium" | "high" | "critical";
      ends: "never" | "on_date" | "after_runs";
      ends_at?: string | null;
      max_runs?: number | null;
    }
  ): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/schedule`), {
      method: "POST",
      body: JSON.stringify(data),
    });
    if (!res.ok) await this.throwError(res, "Failed to start timer");
    return res.json();
  }

  async cancelChatSchedule(sessionId: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/schedule`), {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(`Failed to stop timer: ${res.statusText}`);
    return res.json();
  }

  async getSession(sessionId: string): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`));
    if (!res.ok) throw new Error(`Failed to get session: ${res.statusText}`);
    return res.json();
  }

  async updateSession(sessionId: string, data: { title?: string; mode?: string; model?: string }): Promise<SessionSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`), {
      method: "PATCH",
      body: JSON.stringify(data),
    });
    if (!res.ok) throw new Error(`Failed to update session: ${res.statusText}`);
    return res.json();
  }

  async deleteSession(sessionId: string): Promise<void> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}`), {
      method: "DELETE",
    });
    if (!res.ok && res.status !== 204) throw new Error(`Failed to delete session: ${res.statusText}`);
  }

  async handoffSession(
    sessionId: string,
    payload?: { title?: string; next_steps?: string }
  ): Promise<SessionHandoffResponse> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/handoff`), {
      method: "POST",
      body: JSON.stringify(payload || {}),
    });
    if (!res.ok) await this.throwError(res, "Failed to hand off conversation");
    return res.json();
  }

  async listMessages(sessionId: string): Promise<MessageRecord[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/messages`));
    if (!res.ok) throw new Error(`Failed to get messages: ${res.statusText}`);
    return res.json();
  }

  async getSessionChanges(sessionId: string): Promise<SessionChanges> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/changes`));
    if (!res.ok) throw new Error(`Failed to load changes: ${res.statusText || res.status}`);
    return res.json();
  }

  async postMessage(
    sessionId: string,
    content: string,
    role: string = "user",
    model?: string,
    attachments?: import("./images").ImagePayload[],
  ): Promise<MessageRecord> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/messages`), {
      method: "POST",
      body: JSON.stringify({
        content,
        role,
        ...(model ? { model } : {}),
        ...(attachments && attachments.length ? { attachments } : {}),
      }),
    });
    if (!res.ok) await this.throwError(res, "Failed to post message");
    return res.json();
  }

  /** Steps of the reply being worked on, starting after the `after` calls already received. */
  async getSessionActivity(
    sessionId: string,
    after: number,
  ): Promise<{
    known: boolean;
    running: boolean;
    phase: string;
    current: import("./activity").LiveCurrent | null;
    total: number;
    calls: unknown[];
    started_at_ms: number;
  }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/activity`, { after: String(after) }));
    if (!res.ok) throw new Error(`Failed to load live activity: ${res.statusText}`);
    return res.json();
  }

  /** One picture of a conversation, fetched with the user's login so it can be shown in an <img>. */
  async getAttachmentBlob(sessionId: string, attachmentId: string): Promise<Blob> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/sessions/${sessionId}/attachments/${attachmentId}`));
    if (!res.ok) throw new Error(`Failed to load picture: ${res.statusText}`);
    return res.blob();
  }

  async decideChatDraftPr(
    sessionId: string,
    messageId: string,
    decision: "approve" | "reject",
    overrides?: { title?: string; body?: string },
  ): Promise<MessageRecord> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/sessions/${sessionId}/messages/${messageId}/draft-pr`),
      {
        method: "POST",
        body: JSON.stringify({ decision, ...overrides }),
      },
    );
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const errJson = (await res.json()) as { detail?: unknown };
        if (typeof errJson?.detail === "string") detail = errJson.detail;
      } catch {
        // Fallback to statusText
      }
      throw new Error(detail || `Draft PR ${decision} failed`);
    }
    return res.json();
  }

  async fixMonitoringVulnerabilities(
    sessionId: string,
    messageId: string,
    model?: string,
  ): Promise<{ alert_message: MessageRecord; reply_message: MessageRecord }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/sessions/${sessionId}/messages/${messageId}/fix-vulnerabilities`),
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(model ? { model } : {}),
      },
    );
    if (!res.ok) await this.throwError(res, "Failed to run ORION vulnerability remediation");
    return res.json();
  }

  // --- Model Provider Management ---

  async listProviders(workspaceId?: string): Promise<import("../types/contracts").ProviderInfo[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models", { workspace_id: workspaceId }));
    if (!res.ok) throw new Error(`Failed to list providers: ${res.statusText}`);
    return res.json();
  }

  async discoverProviderModels(
    provider: string,
    workspaceId?: string,
    forceRefresh: boolean = false
  ): Promise<{ provider: string; models: string[]; source: string; verified: boolean; message?: string }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/models/${provider}/discover`, {
        workspace_id: workspaceId,
        force_refresh: forceRefresh ? "true" : undefined,
      }),
      { method: "POST" }
    );
    if (!res.ok) throw new Error(`Failed to discover models: ${res.statusText}`);
    return res.json();
  }

  async testProvider(
    provider: string,
    model?: string,
    apiKey?: string,
    accountId?: string,
    baseUrl?: string,
    extraConfig?: Record<string, unknown>
  ): Promise<{ provider: string; success: boolean; message: string; tested_at?: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models/test"), {
      method: "POST",
      body: JSON.stringify({
        provider,
        model,
        api_key: apiKey,
        account_id: accountId,
        base_url: baseUrl,
        extra_config: extraConfig,
      }),
    });
    if (!res.ok) throw new Error(`Failed to test provider: ${res.statusText}`);
    return res.json();
  }

  async configureProvider(
    provider: string,
    apiKey: string,
    baseUrl?: string,
    accountId?: string,
    extraConfig?: Record<string, unknown>
  ): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/models/configure"), {
      method: "POST",
      body: JSON.stringify({
        provider,
        api_key: apiKey,
        base_url: baseUrl,
        account_id: accountId,
        extra_config: extraConfig,
      }),
    });
    if (!res.ok) throw new Error(`Failed to configure provider: ${res.statusText}`);
    return res.json();
  }

  async removeProvider(provider: string, workspaceId?: string): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/models/${provider}`, { workspace_id: workspaceId }), {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(`Failed to remove provider credential: ${res.statusText}`);
    return res.json();
  }

  async getGithubHealth(): Promise<GitHubHealth> {
    try {
      const res = await this.fetchAuth(this.resolveUrl(GITHUB_HEALTH_PATH));
      const health: GitHubHealth = await res.json();
      if (health.contract_version !== "github-v1") {
        throw new Error("The running API is out of date. Restart the API and web services from this ORION checkout with start.bat.");
      }
      return health;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        throw new Error("The running API is missing the GitHub health endpoint. Restart the API and web services from this ORION checkout with start.bat.");
      }
      throw error;
    }
  }

  async startGitHubOAuth(
    redirectUri?: string,
    desktop = false
  ): Promise<{ authorization_url: string; state: string }> {
    const url = this.resolveUrl("/api/v1/auth/github/start", {
      redirect_uri: redirectUri,
      desktop: desktop ? "true" : undefined,
    });
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to initiate GitHub OAuth: ${res.statusText}`);
    return res.json();
  }

  async listGitHubConnections(): Promise<GitHubConnection[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/connections"));
    if (!res.ok) throw new Error(`Failed to list GitHub connections: ${res.statusText}`);
    return res.json();
  }

  async disconnectGitHubConnection(connectionId: string): Promise<{ status: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/connections/${connectionId}/disconnect`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disconnect GitHub account: ${res.statusText}`);
    return res.json();
  }

  async listGitHubInstallations(): Promise<GitHubInstallation[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/installations"));
    if (!res.ok) throw new Error(`Failed to list GitHub installations: ${res.statusText}`);
    return res.json();
  }

  async getCurrentUser(): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl(AUTH_ME_PATH));
    if (!res.ok) throw new Error(`Failed to load current user: ${res.statusText}`);
    return res.json();
  }

  async logout(): Promise<void> {
    try {
      const res = await this.fetchAuth(this.resolveUrl(AUTH_LOGOUT_PATH), {
        method: "POST",
      });
      if (!res.ok) throw new Error(`Logout failed: ${res.statusText}`);
    } finally {
      if (typeof localStorage !== "undefined") {
        localStorage.removeItem("orion_desktop_session_token");
        localStorage.removeItem("orion_csrf_token");
      }
    }
  }

  async getSupabaseConfig(): Promise<import("../types/contracts").SupabaseConfig> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/config"));
    if (!res.ok) throw new Error(`Failed to get Supabase config: ${res.statusText}`);
    return res.json();
  }

  async configureSupabase(
    payload: import("../types/contracts").ConfigureSupabasePayload
  ): Promise<{ status: string; supabase_url: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/configure"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(`Failed to configure Supabase: ${res.statusText}`);
    return res.json();
  }

  async syncSupabaseSession(accessToken: string): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/supabase/sync"), {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: JSON.stringify({ access_token: accessToken }),
    });
    if (!res.ok) throw new Error(`Failed to sync Supabase session: ${res.statusText}`);
    const data = await res.json();
    // Desktop pairing issues a long-lived ORION session token; drop any stale Supabase JWT.
    setSupabaseAccessToken(null);
    if (typeof localStorage !== "undefined") {
      if (data.csrf_token) {
        localStorage.setItem("orion_csrf_token", data.csrf_token);
      }
      if (data.session_token) {
        localStorage.setItem("orion_desktop_session_token", data.session_token);
      }
    }
    return data.user;
  }

  async initiateDesktopPairing(
    clientChallenge: string
  ): Promise<{ pairing_id: string; authorize_url: string; expires_in_seconds: number; client_secret: string }> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/desktop/pairing/initiate"), {
      method: "POST",
      body: JSON.stringify({ client_challenge: clientChallenge }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new Error(errBody?.detail || `Failed to initiate desktop pairing: ${res.statusText}`);
    }
    return res.json();
  }

  async exchangeDesktopPairing(
    pairingId: string,
    clientNonce: string,
    code: string,
    clientSecret: string
  ): Promise<CurrentUser> {
    const res = await this.fetchAuth(this.resolveUrl("/auth/desktop/pairing/exchange"), {
      method: "POST",
      body: JSON.stringify({
        pairing_id: pairingId,
        client_nonce: clientNonce,
        code,
        client_secret: clientSecret,
      }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new Error(errBody?.detail || `Failed to exchange desktop pairing: ${res.statusText}`);
    }
    const data = await res.json();
    // Desktop pairing issues a long-lived ORION session token; drop any stale Supabase JWT.
    setSupabaseAccessToken(null);
    if (typeof localStorage !== "undefined") {
      if (data.csrf_token) {
        localStorage.setItem("orion_csrf_token", data.csrf_token);
      }
      if (data.session_token) {
        localStorage.setItem("orion_desktop_session_token", data.session_token);
      }
    }
    return data.user;
  }

  async startInstallationSetup(
    workspaceId: string,
    expectedAccountLogin?: string,
    desktop = false
  ): Promise<InstallationSetup> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/installations/start"), {
      method: "POST",
      body: JSON.stringify({
        workspace_id: workspaceId,
        expected_account_login: expectedAccountLogin || null,
        desktop,
      }),
    });
    if (!res.ok) throw new Error(`Failed to start GitHub App installation: ${res.statusText}`);
    return res.json();
  }

  async syncOwnedInstallations(
    workspaceId: string
  ): Promise<{ status: string; bound_installations: number; repositories_synced: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/github/installations/sync-owned"), {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId }),
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new Error(errBody?.detail || `Failed to sync existing installation: ${res.statusText}`);
    }
    return res.json();
  }

  async listInstallationRepositories(installationId: string): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/installations/${installationId}/repositories`));
    if (!res.ok) throw new Error(`Failed to list installation repositories: ${res.statusText}`);
    return res.json();
  }

  async syncInstallationRepositories(installationId: string): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/github/installations/${installationId}/sync`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to sync installation repositories: ${res.statusText}`);
    return res.json();
  }

  async listAutomationRepositories(): Promise<RepositoryAutomation[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/automation/repositories"));
    if (!res.ok) throw new Error(`Failed to list automation repositories: ${res.statusText}`);
    return res.json();
  }

  async enrollRepository(
    repoId: string,
    workspaceId: string,
    options: {
      enable_monitoring?: boolean;
      enable_diagnosis?: boolean;
      enable_repair?: boolean;
      enable_draft_pr?: boolean;
      require_approval?: boolean;
      model_name?: string | null;
      max_runtime_minutes?: number;
      max_cost_usd?: number;
      max_repair_attempts?: number;
      allowed_workflows?: string[];
      allowed_branches?: string[];
    } = {}
  ): Promise<RepositoryAutomation> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/enroll`), {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, ...options }),
    });
    if (!res.ok) throw new Error(`Failed to enroll repository: ${res.statusText}`);
    return res.json();
  }

  async updateRepositoryAutomation(
    repoId: string,
    updates: Partial<
      Pick<
        RepositoryAutomation,
        | "enable_monitoring"
        | "enable_diagnosis"
        | "enable_repair"
        | "enable_draft_pr"
        | "require_approval"
        | "model_name"
        | "max_runtime_minutes"
        | "max_cost_usd"
        | "max_repair_attempts"
        | "allowed_workflows"
        | "allowed_branches"
      >
    >
  ): Promise<RepositoryAutomation> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/automation`), {
      method: "PATCH",
      body: JSON.stringify(updates),
    });
    if (!res.ok) throw new Error(`Failed to update automation policy: ${res.statusText}`);
    return res.json();
  }

  async emergencyDisableRepo(repoId: string): Promise<RepositorySummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/disable`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to disable repository: ${res.statusText}`);
    return res.json();
  }

  async listRepoCIRuns(repoId: string): Promise<CIRun[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/ci-runs`));
    if (!res.ok) throw new Error(`Failed to list CI runs: ${res.statusText}`);
    return res.json();
  }

  async triggerCIRunRepair(repoId: string, runId: string, headSha?: string): Promise<TaskSummary> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/ci-runs/${runId}/repair`), {
      method: "POST",
      body: JSON.stringify({ head_sha: headSha }),
    });
    if (!res.ok) throw new Error(`Failed to trigger CI repair: ${res.statusText}`);
    return res.json();
  }

  // ---------------------------------------------------------------------------
  // Continuous Vulnerability Intelligence & Security Scans
  // ---------------------------------------------------------------------------

  async getSecurityOverview(): Promise<SecurityOverview> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/security/overview"));
    if (!res.ok) throw new Error(`Failed to fetch security overview: ${res.statusText}`);
    return res.json();
  }

  async getRepoSecurityOverview(repoId: string): Promise<RepoSecurityOverview> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/overview`));
    if (!res.ok) throw new Error(`Failed to fetch repository security overview: ${res.statusText}`);
    return res.json();
  }

  async listRepoFindings(
    repoId: string,
    filters?: { severity?: string; category?: string; status?: string; search?: string }
  ): Promise<FindingResponse[]> {
    const url = this.resolveUrl(`/api/v1/repos/${repoId}/security/findings`, filters);
    const res = await this.fetchAuth(url);
    if (!res.ok) throw new Error(`Failed to list findings: ${res.statusText}`);
    return res.json();
  }

  async getFindingDetail(repoId: string, findingId: string): Promise<FindingResponse> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}`));
    if (!res.ok) throw new Error(`Failed to get finding details: ${res.statusText}`);
    return res.json();
  }

  async triggerRepoScan(repoId: string): Promise<ScanResponse> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/scan`), {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Failed to trigger security scan: ${res.statusText}`);
    return res.json();
  }

  async getMonitoringStatus(): Promise<import("../types/api-generated").MonitoringHealth> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/security/monitoring/status"));
    if (!res.ok) throw new Error("Unable to check background monitoring services");
    return res.json();
  }

  async configureMonitoring(
    repoId: string,
    config: { enabled: boolean; auto_repair?: boolean; scan_frequency?: string; monitored_branches?: string[]; active_scanners?: string[] }
  ): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/enroll`), {
      method: "POST",
      body: JSON.stringify(config),
    });
    if (!res.ok) throw new Error(`Failed to configure continuous monitoring: ${res.statusText}`);
    return res.json();
  }

  async updateFindingStatus(
    repoId: string,
    findingId: string,
    status: string,
    reason?: string
  ): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}/status`),
      {
        method: "POST",
        body: JSON.stringify({
          status,
          reason: reason?.trim() || undefined,
          remember_in_memory: true,
        }),
      }
    );
    if (!res.ok) throw new Error(`Failed to update finding status: ${res.statusText}`);
    return res.json();
  }

  async remediateFinding(repoId: string, findingId: string, retryRunId?: string): Promise<RemediationProposalResponse> {
    const query = retryRunId ? `?retry_run_id=${encodeURIComponent(retryRunId)}` : "";
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/repos/${repoId}/security/findings/${findingId}/remediate${query}`),
      {
        method: "POST",
      }
    );
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    return res.json();
  }

  async listRepoScans(repoId: string): Promise<ScanResponse[]> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/repos/${repoId}/security/scans`));
    if (!res.ok) throw new Error(`Failed to list scans: ${res.statusText}`);
    return res.json();
  }

  // ---------------------------------------------------------------------------
  // Settings, Profile, Sessions, Preferences, Notifications, Audit, Exports
  // ---------------------------------------------------------------------------

  private async throwError(res: Response, fallback: string): Promise<never> {
    const body = await res.json().catch(() => null);
    const detail = body?.detail ? String(body.detail) : `${fallback}: ${res.statusText}`;
    throw new ApiError(detail, res.status);
  }

  async getMyProfile(): Promise<AccountProfile> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/profile"));
    if (!res.ok) await this.throwError(res, "Failed to load profile");
    return res.json();
  }

  async updateMyProfile(payload: { display_name: string; avatar_url?: string | null }): Promise<AccountProfile> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/profile"), {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to update profile");
    return res.json();
  }

  async deleteMyAccount(confirmation: string): Promise<{ status: string; sessions_revoked: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/account"), {
      method: "DELETE",
      body: JSON.stringify({ confirmation }),
    });
    if (!res.ok) await this.throwError(res, "Failed to delete account");
    return res.json();
  }

  async listMySessions(): Promise<AuthSessionItem[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions"));
    if (!res.ok) await this.throwError(res, "Failed to list active sessions");
    return res.json();
  }

  async revokeMySession(sessionId: string): Promise<{ session_id: string; revoked: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/users/me/sessions/${sessionId}`), {
      method: "DELETE",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke session");
    return res.json();
  }

  async revokeOtherSessions(): Promise<{
    revoked_count: number;
    orion_sessions_revoked: boolean;
    provider_sessions_revoked: boolean;
    notice: string;
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions/revoke-others"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke other sessions");
    return res.json();
  }

  async revokeAllSessions(): Promise<{
    revoked_count: number;
    orion_sessions_revoked: boolean;
    provider_sessions_revoked: boolean;
    notice: string;
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/sessions/revoke-all"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to revoke all sessions");
    return res.json();
  }

  async getUserPreferences(): Promise<PreferencesEnvelope<UserPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/preferences"));
    if (!res.ok) await this.throwError(res, "Failed to load user preferences");
    return res.json();
  }

  async updateUserPreferences(
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<UserPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/preferences"), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to save user preferences");
    return res.json();
  }

  async getWorkspacePreferences(workspaceId: string): Promise<PreferencesEnvelope<WorkspacePreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/preferences`));
    if (!res.ok) await this.throwError(res, "Failed to load workspace preferences");
    return res.json();
  }

  async updateWorkspacePreferences(
    workspaceId: string,
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<WorkspacePreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/workspaces/${workspaceId}/preferences`), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to save workspace preferences");
    return res.json();
  }

  async getMyShortcuts(): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts"));
    if (!res.ok) await this.throwError(res, "Failed to load keyboard shortcuts");
    return res.json();
  }

  async updateMyShortcuts(
    bindings: Record<string, string>,
    expectedVersion?: number
  ): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts"), {
      method: "PATCH",
      body: JSON.stringify({ bindings, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to update keyboard shortcuts");
    return res.json();
  }

  async resetMyShortcuts(): Promise<ShortcutsEnvelope> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/shortcuts/reset"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to reset keyboard shortcuts");
    return res.json();
  }

  async listNotifications(unreadOnly = false): Promise<NotificationsListResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/notifications", { unread_only: unreadOnly ? "true" : undefined })
    );
    if (!res.ok) await this.throwError(res, "Failed to load notifications");
    return res.json();
  }

  async markNotificationRead(id: string): Promise<{ id: string; is_read: boolean }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/notifications/${id}/read`), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to mark notification read");
    return res.json();
  }

  async markAllNotificationsRead(): Promise<{ marked_read: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/read-all"), {
      method: "POST",
    });
    if (!res.ok) await this.throwError(res, "Failed to mark all notifications read");
    return res.json();
  }

  async getNotificationPreferences(): Promise<PreferencesEnvelope<NotificationPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/preferences"));
    if (!res.ok) await this.throwError(res, "Failed to load notification preferences");
    return res.json();
  }

  async updateNotificationPreferences(
    preferences: Record<string, unknown>,
    expectedVersion?: number
  ): Promise<PreferencesEnvelope<NotificationPreferencesData>> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/notifications/preferences"), {
      method: "PATCH",
      body: JSON.stringify({ preferences, expected_version: expectedVersion }),
    });
    if (!res.ok) await this.throwError(res, "Failed to update notification preferences");
    return res.json();
  }

  async listAuditEvents(filters?: {
    repo_id?: string;
    actor_id?: string;
    action?: string;
    decision?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
    offset?: number;
  }): Promise<AuditEventRecord[]> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/audit-events", {
        repo_id: filters?.repo_id,
        actor_id: filters?.actor_id,
        action: filters?.action,
        decision: filters?.decision,
        date_from: filters?.date_from,
        date_to: filters?.date_to,
        limit: filters?.limit !== undefined ? String(filters.limit) : undefined,
        offset: filters?.offset !== undefined ? String(filters.offset) : undefined,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load audit events");
    return res.json();
  }

  async exportAuditEvents(repoId?: string, action?: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/audit-events/export", { repo_id: repoId, action })
    );
    if (!res.ok) await this.throwError(res, "Failed to export audit logs");
    return res.json();
  }

  async listDataExports(): Promise<ExportJobSummary[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/exports"));
    if (!res.ok) await this.throwError(res, "Failed to list exports");
    return res.json();
  }

  async createDataExport(
    kind: "chat_history" | "settings" | "task_history" | "audit_logs",
    workspaceId?: string
  ): Promise<ExportJobSummary> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/exports"), {
      method: "POST",
      body: JSON.stringify({ kind, workspace_id: workspaceId }),
    });
    if (!res.ok) await this.throwError(res, "Failed to create export");
    return res.json();
  }

  async downloadDataExport(exportId: string): Promise<Record<string, unknown>> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/data/exports/${exportId}`));
    if (!res.ok) await this.throwError(res, "Failed to download export");
    return res.json();
  }

  async archiveConversations(sessionIds: string[], allSessions = false): Promise<{ archived_count: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/conversations/archive"), {
      method: "POST",
      body: JSON.stringify({ session_ids: sessionIds, all_sessions: allSessions }),
    });
    if (!res.ok) await this.throwError(res, "Failed to archive conversations");
    return res.json();
  }

  async deleteConversations(
    sessionIds: string[],
    allSessions = false,
    confirmation?: string
  ): Promise<{ deleted_count: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/data/conversations/delete"), {
      method: "POST",
      body: JSON.stringify({ session_ids: sessionIds, all_sessions: allSessions, confirmation }),
    });
    if (!res.ok) await this.throwError(res, "Failed to delete conversations");
    return res.json();
  }

  async listMyDevices(): Promise<DeviceRegistrationItem[]> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/users/me/devices"));
    if (!res.ok) await this.throwError(res, "Failed to list registered devices");
    return res.json();
  }

  async upsertMyDevice(
    deviceId: string,
    payload: { device_name: string; platform: string; app_version: string; preferences: Record<string, unknown> }
  ): Promise<DeviceRegistrationItem> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/users/me/devices/${deviceId}`), {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to register device");
    return res.json();
  }

  async getUsageSummary(workspaceId?: string): Promise<UsageSummary> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/usage/summary", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load usage summary");
    return res.json();
  }

  // --- Subscription & Billing ---

  async getBillingCatalog(): Promise<import("../types/billing").BillingCatalogResponse> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/billing/catalog"));
    if (!res.ok) await this.throwError(res, "Failed to load billing catalog");
    return res.json();
  }

  async getBillingOverview(workspaceId?: string): Promise<import("../types/billing").BillingOverview> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/overview", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load billing overview");
    return res.json();
  }

  async quoteBilling(
    selection: import("../types/billing").BillingSelection,
    workspaceId?: string
  ): Promise<import("../types/billing").BillingQuote> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/quote", { workspace_id: workspaceId }),
      { method: "POST", body: JSON.stringify(selection) }
    );
    if (!res.ok) await this.throwError(res, "Failed to calculate billing quote");
    return res.json();
  }

  async subscribeBilling(
    selection: import("../types/billing").BillingSelection,
    workspaceId?: string
  ): Promise<import("../types/billing").BillingCheckoutResult> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/subscription", { workspace_id: workspaceId }),
      { method: "POST", body: JSON.stringify(selection) }
    );
    if (!res.ok) await this.throwError(res, "Failed to update subscription");
    return res.json();
  }

  async updateBillingPayg(
    payload: { overage_enabled?: boolean; monthly_spend_cap_cents?: number },
    workspaceId?: string
  ): Promise<{
    subscription: import("../types/billing").BillingSubscription;
    entitlements: import("../types/billing").BillingEntitlements;
  }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/subscription/payg", { workspace_id: workspaceId }),
      { method: "PATCH", body: JSON.stringify(payload) }
    );
    if (!res.ok) await this.throwError(res, "Failed to save pay-as-you-go controls");
    return res.json();
  }

  async purchaseBillingCredits(
    payload: { credits: number; idempotency_key?: string },
    workspaceId?: string
  ): Promise<import("../types/billing").BillingCreditPurchaseResult> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/credits/purchase", { workspace_id: workspaceId }),
      { method: "POST", body: JSON.stringify(payload) }
    );
    if (!res.ok) await this.throwError(res, "Failed to purchase workflow credits");
    return res.json();
  }

  async cancelBillingSubscription(
    atPeriodEnd: boolean = true,
    workspaceId?: string
  ): Promise<{
    subscription: import("../types/billing").BillingSubscription;
    entitlements: import("../types/billing").BillingEntitlements;
  }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/subscription/cancel", { workspace_id: workspaceId }),
      { method: "POST", body: JSON.stringify({ at_period_end: atPeriodEnd }) }
    );
    if (!res.ok) await this.throwError(res, "Failed to cancel subscription");
    return res.json();
  }

  async resumeBillingSubscription(workspaceId?: string): Promise<{
    subscription: import("../types/billing").BillingSubscription;
    entitlements: import("../types/billing").BillingEntitlements;
  }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/subscription/resume", { workspace_id: workspaceId }),
      { method: "POST" }
    );
    if (!res.ok) await this.throwError(res, "Failed to resume subscription");
    return res.json();
  }

  async getBillingEntitlements(params?: {
    platform?: import("../types/billing").BillingPlatform;
    deviceId?: string;
    workspaceId?: string;
  }): Promise<import("../types/billing").BillingEntitlements> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/entitlements", {
        workspace_id: params?.workspaceId,
        platform: params?.platform,
        device_id: params?.deviceId,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load workspace entitlements");
    return res.json();
  }

  async syncBillingEntitlements(
    payload: { platform: import("../types/billing").BillingPlatform; device_id?: string },
    workspaceId?: string
  ): Promise<import("../types/billing").BillingEntitlements> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/entitlements/sync", { workspace_id: workspaceId }),
      { method: "POST", body: JSON.stringify(payload) }
    );
    if (!res.ok) await this.throwError(res, "Failed to synchronize workspace entitlements");
    return res.json();
  }

  async getBillingUsage(workspaceId?: string): Promise<import("../types/billing").BillingUsageResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/usage", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load billing usage");
    return res.json();
  }

  async getBillingPayments(workspaceId?: string): Promise<{
    payments: import("../types/billing").BillingPaymentRecord[];
  }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/payments", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load payment history");
    return res.json();
  }

  async getBillingInvoices(workspaceId?: string): Promise<{
    invoices: import("../types/billing").BillingInvoiceRecord[];
  }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/billing/invoices", { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to load invoices");
    return res.json();
  }

  async downloadBillingInvoice(invoiceId: string, workspaceId?: string): Promise<string> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/billing/invoices/${invoiceId}/download`, { workspace_id: workspaceId })
    );
    if (!res.ok) await this.throwError(res, "Failed to download invoice");
    return res.text();
  }

  async removeProviderCredential(provider: string, workspaceId?: string): Promise<{ provider: string; status: string }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/models/${provider}`, { workspace_id: workspaceId }),
      { method: "DELETE" }
    );
    if (!res.ok) await this.throwError(res, "Failed to remove provider credential");
    return res.json();
  }

  async getReadiness(): Promise<{ status: string; dependencies: { name: string; status: string; details?: Record<string, unknown> }[] }> {
    const res = await this.fetchAuth(this.resolveUrl("/health/ready"));
    if (!res.ok) throw new Error("Failed to check readiness");
    return res.json();
  }

  async getMemoryStatus(params?: { workspace_id?: string; repo_id?: string }): Promise<MemoryStatusResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/memory/status", {
        workspace_id: params?.workspace_id,
        repo_id: params?.repo_id,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load Geniffy memory status");
    return res.json();
  }

  async updateMemorySettings(payload: {
    scope: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
    enabled?: boolean;
    auto_retrieve?: boolean;
    auto_save?: boolean;
    approval_policy?: "auto_verified_only" | "auto_all_sanitized" | "manual_approval";
    retention_days?: number | null;
  }): Promise<MemoryScopeConfig> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/settings"), {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to save memory settings");
    return res.json();
  }

  async inspectMemoryScope(params: {
    scope: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
    q?: string;
    limit?: number;
    cursor?: number;
  }): Promise<MemoryInspectResponse> {
    const endpoint =
      params.scope === "user"
        ? "/api/v1/memory/user"
        : params.scope === "workspace"
          ? "/api/v1/memory/workspace"
          : "/api/v1/memory/repository";
    const res = await this.fetchAuth(
      this.resolveUrl(endpoint, {
        workspace_id: params.workspace_id || undefined,
        repo_id: params.repo_id || undefined,
        q: params.q || undefined,
        limit: params.limit ? String(params.limit) : undefined,
        cursor: params.cursor ? String(params.cursor) : undefined,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to inspect memory space");
    return res.json();
  }

  async correctMemoryItem(
    scope: MemoryScope,
    memoryId: number,
    payload: { text: string; workspace_id?: string | null; repo_id?: string | null }
  ): Promise<{ status: string; memory_id: number }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/memory/${scope}/items/${memoryId}`),
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      }
    );
    if (!res.ok) await this.throwError(res, "Failed to update memory item");
    return res.json();
  }

  async deleteMemoryItem(
    scope: MemoryScope,
    memoryId: number,
    params?: { workspace_id?: string | null; repo_id?: string | null }
  ): Promise<{ status: string; memory_id: number }> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/memory/${scope}/items/${memoryId}`, {
        workspace_id: params?.workspace_id || undefined,
        repo_id: params?.repo_id || undefined,
      }),
      { method: "DELETE" }
    );
    if (!res.ok) await this.throwError(res, "Failed to delete memory item");
    return res.json();
  }

  async listMemorySync(params?: {
    workspace_id?: string;
    repo_id?: string;
    status?: string;
    limit?: number;
  }): Promise<{ events: MemorySyncEventItem[]; audits: MemoryAuditItem[] }> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/memory/sync", {
        workspace_id: params?.workspace_id,
        repo_id: params?.repo_id,
        status: params?.status,
        limit: params?.limit ? String(params.limit) : undefined,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load memory synchronization history");
    return res.json();
  }

  async retryMemorySync(payload: {
    event_ids?: string[];
    workspace_id?: string | null;
    repo_id?: string | null;
    dispatch_now?: boolean;
    wait_for_indexing?: boolean;
  }): Promise<{ requeued: number; dispatch?: Record<string, number> | null }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/sync/retry"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to retry memory synchronization");
    return res.json();
  }

  async fetchMemoryItem(
    scope: MemoryScope,
    memoryId: number,
    params?: { workspace_id?: string | null; repo_id?: string | null }
  ): Promise<MemoryDetailRecord> {
    const res = await this.fetchAuth(
      this.resolveUrl(`/api/v1/memory/${scope}/items/${memoryId}`, {
        workspace_id: params?.workspace_id || undefined,
        repo_id: params?.repo_id || undefined,
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to fetch memory detail");
    return res.json();
  }

  async askMemoryQuestion(payload: {
    scope: MemoryScope;
    question: string;
    workspace_id?: string | null;
    repo_id?: string | null;
  }): Promise<{ scope: MemoryScope; space_id: string; answer: string; sources: Array<Record<string, unknown>> }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/ask"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to query Geniffy memory");
    return res.json();
  }

  async createSessionHandoff(payload: {
    repo_id: string;
    workspace_id?: string | null;
    session_id?: string | null;
    branch?: string;
    commit_sha?: string | null;
    context?: string;
    objective?: string;
    completed?: string;
    decisions?: string;
    evidence?: string;
    unresolved?: string;
    next_actions?: string;
    source_agent?: "orion" | "opencode" | "codex" | "chatgpt";
    destination_agent?: string;
    task_id?: string | null;
    done?: string;
    next_steps?: string;
    broken?: string;
    failed_approaches?: string;
    verified_knowledge?: string;
    files_changed?: string[];
    verified?: boolean | null;
    dispatch_now?: boolean;
    wait_for_indexing?: boolean;
  }): Promise<{
    event_id: string;
    status: string;
    space_id: string;
    external_source_id?: string | null;
    last_error?: string | null;
    project_identity?: MemoryProjectIdentity | null;
    source_agent?: string;
    destination_agent?: string;
    sections?: string[];
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/handoff"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to save session handoff");
    return res.json();
  }

  async recordAgentExchangeMarker(payload: {
    repo_id: string;
    workspace_id?: string | null;
    agent_source: "orion" | "opencode" | "codex" | "chatgpt";
    destination_agent?: string;
    marker: string;
    content?: string;
    task_id?: string | null;
    dispatch_now?: boolean;
    wait_for_indexing?: boolean;
  }): Promise<{
    event_id: string;
    status: string;
    space_id: string;
    external_source_id?: string | null;
    last_error?: string | null;
    marker: string;
    queued: boolean;
    synced: boolean;
  }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/exchange"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to record exchange marker");
    return res.json();
  }

  async saveAgentSession(payload: {
    scope?: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
    session_id: string;
    title?: string;
    messages: Array<{ role: string; content: string }>;
  }): Promise<{ source_id?: string | null; status: string; messages_saved: number }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/session/save"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to save agent session");
    return res.json();
  }

  async runCrossAgentDemo(payload: {
    repo_id: string;
    workspace_id?: string | null;
    issue_title?: string;
    wait_for_indexing?: boolean;
  }): Promise<CrossAgentDemoResult> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/demo/cross-agent"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Cross-agent continuity demo failed");
    return res.json();
  }

  async getMemoryUsage(): Promise<MemoryUsageResponse> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/usage"));
    if (!res.ok) await this.throwError(res, "Failed to load Geniffy usage");
    return res.json();
  }

  async exportMemoryScope(payload: {
    scope: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
  }): Promise<{ scope: MemoryScope; owner_id: string; exported_at: string; data: Record<string, unknown> }> {
    const res = await this.fetchAuth(this.resolveUrl("/api/v1/memory/export"), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to export memories");
    return res.json();
  }

  async deleteMemoryScope(
    scope: MemoryScope,
    payload: { confirmation: string; workspace_id?: string | null; repo_id?: string | null }
  ): Promise<{ status: string; scope: MemoryScope; owner_id: string }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/memory/${scope}`), {
      method: "DELETE",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to delete memory scope");
    return res.json();
  }

  async listMemorySkills(params: {
    scope: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
    limit?: number;
  }): Promise<MemorySkillsResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/memory/skills", {
        scope: params.scope,
        workspace_id: params.workspace_id || undefined,
        repo_id: params.repo_id || undefined,
        limit: String(params.limit ?? 50),
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load Geniffy skills");
    return res.json();
  }

  async recordMemorySkillOutcome(
    skillId: number,
    payload: {
      scope: MemoryScope;
      workspace_id?: string | null;
      repo_id?: string | null;
      helped: boolean;
    }
  ): Promise<{ status: string; skill_id: number; helped: boolean; result: Record<string, unknown> }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/memory/skills/${skillId}/outcome`), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to record skill outcome");
    return res.json();
  }

  async retireMemorySkill(
    skillId: number,
    payload: { scope: MemoryScope; workspace_id?: string | null; repo_id?: string | null }
  ): Promise<{ status: string; skill_id: number; result: Record<string, unknown> }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/memory/skills/${skillId}/retire`), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to retire skill");
    return res.json();
  }

  async restoreMemorySkill(
    skillId: number,
    payload: { scope: MemoryScope; workspace_id?: string | null; repo_id?: string | null }
  ): Promise<{ status: string; skill_id: number; result: Record<string, unknown> }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/memory/skills/${skillId}/restore`), {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to restore skill");
    return res.json();
  }

  async getMemoryTimeline(params: {
    scope: MemoryScope;
    workspace_id?: string | null;
    repo_id?: string | null;
    intention_status?: "open" | "done" | "all";
    limit?: number;
  }): Promise<MemoryTimelineResponse> {
    const res = await this.fetchAuth(
      this.resolveUrl("/api/v1/memory/timeline", {
        scope: params.scope,
        workspace_id: params.workspace_id || undefined,
        repo_id: params.repo_id || undefined,
        intention_status: params.intention_status || "open",
        limit: String(params.limit ?? 25),
      })
    );
    if (!res.ok) await this.throwError(res, "Failed to load memory timeline");
    return res.json();
  }

  async updateMemoryIntention(
    intentionId: number,
    payload: {
      scope: MemoryScope;
      workspace_id?: string | null;
      repo_id?: string | null;
      status: "done" | "open" | "dismissed";
    }
  ): Promise<{ status: string; intention_id: number; result: Record<string, unknown> }> {
    const res = await this.fetchAuth(this.resolveUrl(`/api/v1/memory/intentions/${intentionId}`), {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    if (!res.ok) await this.throwError(res, "Failed to update intention");
    return res.json();
  }
}

export const api = new OrionApiClient();
