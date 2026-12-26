package com.orion.android.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

@Serializable
data class HealthResponse(
    val status: String = "ok",
    val version: String? = null,
)

@Serializable
data class WorkspaceMembershipInfo(
    @SerialName("workspace_id") val workspaceId: String = "",
    @SerialName("workspace_name") val workspaceName: String = "",
    val role: String = "viewer",
)

@Serializable
data class CurrentUserResponse(
    val id: String = "",
    @SerialName("github_user_id") val githubUserId: Long? = null,
    @SerialName("supabase_user_id") val supabaseUserId: String? = null,
    val email: String? = null,
    @SerialName("avatar_url") val avatarUrl: String? = null,
    @SerialName("display_name") val displayName: String = "",
    val workspaces: List<WorkspaceMembershipInfo> = emptyList(),
)

@Serializable
data class AccountProfileResponse(
    val id: String = "",
    @SerialName("display_name") val displayName: String = "",
    val email: String? = null,
    @SerialName("avatar_url") val avatarUrl: String? = null,
    @SerialName("github_user_id") val githubUserId: Long? = null,
    @SerialName("github_username") val githubUsername: String? = null,
    @SerialName("supabase_user_id") val supabaseUserId: String? = null,
    @SerialName("sign_in_provider") val signInProvider: String = "",
    @SerialName("linked_providers") val linkedProviders: List<String> = emptyList(),
    @SerialName("created_at") val createdAt: String? = null,
    val workspaces: List<WorkspaceMembershipInfo> = emptyList(),
)

@Serializable
data class DevLoginRequest(
    @SerialName("github_user_id") val githubUserId: Long = 100001L,
    @SerialName("display_name") val displayName: String = "ORION Mobile",
    @SerialName("workspace_name") val workspaceName: String = "Default Workspace",
    val role: String = "admin",
)

@Serializable
data class LoginResponse(
    @SerialName("csrf_token") val csrfToken: String = "",
    @SerialName("session_token") val sessionToken: String? = null,
    val user: CurrentUserResponse? = null,
)

@Serializable
data class SupabaseConfigResponse(
    @SerialName("supabase_url") val supabaseUrl: String = "",
    @SerialName("supabase_anon_key") val supabaseAnonKey: String = "",
    val configured: Boolean = false,
)

@Serializable
data class SupabaseSyncRequest(
    @SerialName("access_token") val accessToken: String,
)

@Serializable
data class DesktopPairingInitiateRequest(
    @SerialName("client_challenge") val clientChallenge: String,
)

@Serializable
data class DesktopPairingInitiateResponse(
    @SerialName("pairing_id") val pairingId: String = "",
    @SerialName("authorize_url") val authorizeUrl: String = "",
    @SerialName("expires_in_seconds") val expiresInSeconds: Int = 300,
    @SerialName("client_secret") val clientSecret: String = "",
)

@Serializable
data class DesktopPairingExchangeRequest(
    @SerialName("pairing_id") val pairingId: String,
    @SerialName("client_nonce") val clientNonce: String,
    val code: String,
    @SerialName("client_secret") val clientSecret: String,
)

@Serializable
data class SessionResponse(
    val id: String,
    @SerialName("workspace_id") val workspaceId: String = "",
    @SerialName("repo_id") val repoId: String? = null,
    val title: String? = null,
    @SerialName("repo_full_name") val repoFullName: String? = null,
    val model: String = "",
    val mode: String = "",
    @SerialName("permission_profile") val permissionProfile: String = "",
    val status: String = "",
    @SerialName("updated_at") val updatedAt: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
)

@Serializable
data class CreateSessionRequest(
    val title: String = "New Chat",
    @SerialName("repo_id") val repoId: String? = null,
    val model: String = "gemini:gemini-3.8-flash",
)

@Serializable
data class MessageResponse(
    val id: String = "",
    @SerialName("session_id") val sessionId: String = "",
    val role: String = "assistant",
    val content: String = "",
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("verification_json") val verificationJson: JsonElement? = null,
)

@Serializable
data class SendMessageRequest(
    val content: String,
    val model: String? = null,
)

@Serializable
data class UpdateSessionRequest(
    val title: String? = null,
    val mode: String? = null,
    val model: String? = null,
)

@Serializable
data class DraftPrProposal(
    @SerialName("proposal_id") val proposalId: String = "",
    val status: String = "pending_approval",
    @SerialName("repo_id") val repoId: String? = null,
    @SerialName("repo_full_name") val repoFullName: String = "",
    @SerialName("base_branch") val baseBranch: String = "main",
    @SerialName("base_commit_sha") val baseCommitSha: String? = null,
    @SerialName("head_branch") val headBranch: String = "",
    val title: String = "",
    val body: String = "",
    val files: List<DraftPrFile> = emptyList(),
    @SerialName("diff_preview") val diffPreview: String? = null,
    @SerialName("diff_truncated") val diffTruncated: Boolean = false,
    @SerialName("tests_status") val testsStatus: String? = null,
    @SerialName("pr_number") val prNumber: Int? = null,
    @SerialName("pr_url") val prUrl: String? = null,
    @SerialName("commit_sha") val commitSha: String? = null,
    @SerialName("decided_by") val decidedBy: String? = null,
    @SerialName("decided_at") val decidedAt: String? = null,
)

@Serializable
data class DraftPrFile(
    val path: String = "",
    val status: String = "",
)

@Serializable
data class DraftPrDecisionRequest(
    val decision: String,
    val title: String? = null,
    val body: String? = null,
)

@Serializable
data class FixVulnerabilitiesRequest(
    val model: String? = null,
)

@Serializable
data class FixVulnerabilitiesResponse(
    @SerialName("alert_message") val alertMessage: MessageResponse? = null,
    @SerialName("reply_message") val replyMessage: MessageResponse? = null,
)

@Serializable
data class MonitoringAlertPayload(
    @SerialName("repo_id") val repoId: String = "",
    @SerialName("repo_full_name") val repoFullName: String = "",
    @SerialName("scan_id") val scanId: String = "",
    val branch: String = "",
    @SerialName("commit_sha") val commitSha: String? = null,
    @SerialName("findings_count") val findingsCount: Int = 0,
    @SerialName("critical_count") val criticalCount: Int = 0,
    @SerialName("high_count") val highCount: Int = 0,
    @SerialName("medium_count") val mediumCount: Int = 0,
    @SerialName("low_count") val lowCount: Int = 0,
    val status: String = "detected",
)

@Serializable
data class GeniffyMemoryInfo(
    val degraded: Boolean = false,
    @SerialName("memory_count") val memoryCount: Int = 0,
    @SerialName("failed_attempts_count") val failedAttemptsCount: Int = 0,
    @SerialName("verified_fixes_count") val verifiedFixesCount: Int = 0,
    @SerialName("handoffs_count") val handoffsCount: Int = 0,
    @SerialName("briefing_present") val briefingPresent: Boolean = false,
)

@Serializable
data class VerificationInfo(
    @SerialName("duration_ms") val durationMs: Long? = null,
    @SerialName("tests_status") val testsStatus: String? = null,
    @SerialName("draft_pr_proposal") val draftPrProposal: DraftPrProposal? = null,
    @SerialName("monitoring_alert") val monitoringAlert: MonitoringAlertPayload? = null,
    @SerialName("geniffy_memory") val geniffyMemory: GeniffyMemoryInfo? = null,
)

// GitHub Auth, App Installations & Repository Consent
@Serializable
data class GitHubOAuthStartResponse(
    @SerialName("authorization_url") val authorizationUrl: String = "",
    val state: String = "",
)

@Serializable
data class GitHubConnectionSummary(
    val id: String = "",
    @SerialName("github_user_id") val githubUserId: Long = 0,
    @SerialName("github_username") val githubUsername: String = "",
    val scope: String = "",
    @SerialName("connected_at") val connectedAt: String? = null,
    val active: Boolean = false,
)

@Serializable
data class InstallationSummary(
    val id: String = "",
    @SerialName("workspace_id") val workspaceId: String = "",
    @SerialName("github_installation_id") val githubInstallationId: Long = 0,
    @SerialName("installation_owner") val installationOwner: String? = null,
    @SerialName("account_type") val accountType: String = "User",
    val active: Boolean = false,
    val verified: Boolean = false,
)

@Serializable
data class StartInstallationSetupRequest(
    @SerialName("workspace_id") val workspaceId: String,
    @SerialName("expected_account_login") val expectedAccountLogin: String? = null,
    val desktop: Boolean = true,
)

@Serializable
data class StartInstallationSetupResponse(
    val state: String = "",
    @SerialName("install_url") val installUrl: String = "",
    @SerialName("expires_at") val expiresAt: String? = null,
)

@Serializable
data class SyncOwnedInstallationsRequest(
    @SerialName("workspace_id") val workspaceId: String? = null,
)

@Serializable
data class GitHubHealth(
    val configured: Boolean = false,
    @SerialName("oauth_configured") val oauthConfigured: Boolean = false,
    @SerialName("app_configured") val appConfigured: Boolean = false,
    @SerialName("app_verified") val appVerified: Boolean = false,
    @SerialName("app_name") val appName: String? = null,
    @SerialName("app_slug") val appSlug: String? = null,
    val status: String? = null,
    val message: String? = null,
    val diagnostics: List<String> = emptyList(),
)

@Serializable
data class RepositoryConsentInfo(
    val id: String = "",
    @SerialName("installation_id") val installationId: String = "",
    @SerialName("workspace_id") val workspaceId: String = "",
    @SerialName("github_repo_id") val githubRepoId: Long = 0,
    @SerialName("full_name") val fullName: String = "",
    @SerialName("default_branch") val defaultBranch: String = "main",
    @SerialName("is_private") val isPrivate: Boolean = false,
    val enabled: Boolean = false,
    @SerialName("enable_monitoring") val enableMonitoring: Boolean = false,
    @SerialName("enable_diagnosis") val enableDiagnosis: Boolean = false,
    @SerialName("enable_repair") val enableRepair: Boolean = false,
    @SerialName("enable_draft_pr") val enableDraftPr: Boolean = false,
    @SerialName("require_approval") val requireApproval: Boolean = true,
    @SerialName("model_name") val modelName: String? = null,
    @SerialName("max_runtime_minutes") val maxRuntimeMinutes: Int = 45,
    @SerialName("max_cost_usd") val maxCostUsd: Double = 5.0,
    @SerialName("max_repair_attempts") val maxRepairAttempts: Int = 3,
)

@Serializable
data class UpdateAutomationRequest(
    @SerialName("enable_monitoring") val enableMonitoring: Boolean? = null,
    @SerialName("enable_diagnosis") val enableDiagnosis: Boolean? = null,
    @SerialName("enable_repair") val enableRepair: Boolean? = null,
    @SerialName("enable_draft_pr") val enableDraftPr: Boolean? = null,
    @SerialName("require_approval") val requireApproval: Boolean? = null,
    @SerialName("model_name") val modelName: String? = null,
)

// AI Inference Providers
@Serializable
data class ModelSpecInfo(
    val id: String = "",
    @SerialName("display_name") val displayName: String = "",
    @SerialName("context_window") val contextWindow: Int = 128000,
    @SerialName("supports_streaming") val supportsStreaming: Boolean = true,
    @SerialName("supports_tool_calls") val supportsToolCalls: Boolean = true,
    @SerialName("supports_vision") val supportsVision: Boolean = false,
)

@Serializable
data class ProviderInfo(
    val name: String = "",
    @SerialName("display_name") val displayName: String = "",
    val category: String = "",
    @SerialName("provider_type") val providerType: String = "",
    @SerialName("auth_method") val authMethod: String = "api_key",
    val available: Boolean = false,
    @SerialName("cooldown_remaining_s") val cooldownRemainingS: Double = 0.0,
    val models: List<String> = emptyList(),
    @SerialName("model_specs") val modelSpecs: List<ModelSpecInfo> = emptyList(),
    @SerialName("default_model") val defaultModel: String = "",
    @SerialName("default_base_url") val defaultBaseUrl: String? = null,
    @SerialName("allow_custom_base_url") val allowCustomBaseUrl: Boolean = false,
    @SerialName("supports_discovery") val supportsDiscovery: Boolean = true,
    @SerialName("required_fields") val requiredFields: List<String> = emptyList(),
    @SerialName("setup_hint") val setupHint: String = "",
    @SerialName("has_api_key") val hasApiKey: Boolean = false,
    @SerialName("configured_base_url") val configuredBaseUrl: String? = null,
    @SerialName("configured_account_id") val configuredAccountId: String? = null,
    @SerialName("last_tested_at") val lastTestedAt: String? = null,
    @SerialName("last_test_ok") val lastTestOk: Boolean? = null,
    @SerialName("last_test_message") val lastTestMessage: String? = null,
)

@Serializable
data class ConfigureProviderRequest(
    val provider: String,
    @SerialName("api_key") val apiKey: String = "",
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("base_url") val baseUrl: String? = null,
    @SerialName("account_id") val accountId: String? = null,
)

@Serializable
data class TestConnectionRequest(
    val provider: String,
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("account_id") val accountId: String? = null,
    val model: String? = null,
    @SerialName("api_key") val apiKey: String? = null,
    @SerialName("base_url") val baseUrl: String? = null,
)

@Serializable
data class TestConnectionResponse(
    val provider: String = "",
    val success: Boolean = false,
    val message: String = "",
    @SerialName("tested_at") val testedAt: String? = null,
)

@Serializable
data class DiscoverModelsResponse(
    val provider: String = "",
    val models: List<String> = emptyList(),
    val source: String = "",
    val verified: Boolean = false,
    val message: String? = null,
)

// Security monitoring & findings
@Serializable
data class MonitoringHealth(
    val operational: Boolean = false,
    @SerialName("broker_ready") val brokerReady: Boolean = false,
    @SerialName("worker_ready") val workerReady: Boolean = false,
    @SerialName("scheduler_ready") val schedulerReady: Boolean = false,
    @SerialName("repair_runner_message") val repairRunnerMessage: String? = null,
    @SerialName("github_writes_enabled") val githubWritesEnabled: Boolean? = null,
    val message: String = "",
)

@Serializable
data class SecurityOverview(
    @SerialName("total_open_findings") val openFindings: Int = 0,
    @SerialName("total_findings") val totalFindings: Int = 0,
    @SerialName("critical_count") val criticalCount: Int = 0,
    @SerialName("high_count") val highCount: Int = 0,
    @SerialName("medium_count") val mediumCount: Int = 0,
    @SerialName("low_count") val lowCount: Int = 0,
    @SerialName("monitored_repos") val monitoredRepos: Int = 0,
)

@Serializable
data class SecurityFinding(
    val id: String = "",
    val title: String = "",
    val severity: String = "medium",
    val category: String = "",
    val scanner: String = "",
    val status: String = "open",
    @SerialName("file_path") val filePath: String = "",
    @SerialName("line_start") val lineStart: Int? = null,
    val description: String = "",
    val cwe: String? = null,
    val cve: String? = null,
)

@Serializable
data class ApprovalRequest(
    val id: String = "",
    @SerialName("run_id") val runId: String = "",
    @SerialName("action_id") val actionId: String = "",
    @SerialName("argument_hash") val argumentHash: String = "",
    @SerialName("proposed_tool") val proposedTool: String = "",
    val arguments: JsonElement? = null,
    @SerialName("risk_class") val riskClass: String = "",
    @SerialName("required_role") val requiredRole: String = "",
    val status: String = "pending",
    val reason: String = "",
    @SerialName("expires_at") val expiresAt: String? = null,
    @SerialName("decided_by") val decidedBy: String? = null,
    @SerialName("decided_at") val decidedAt: String? = null,
)

@Serializable
data class ApprovalDecisionRequest(
    val decision: String,
    @SerialName("argument_hash") val argumentHash: String? = null,
    val reason: String? = null,
)

@Serializable
data class MemorySyncCounts(
    val pending: Int = 0,
    val failed: Int = 0,
    @SerialName("dead_letter") val deadLetter: Int = 0,
    val synced: Int = 0,
    @SerialName("awaiting_approval") val awaitingApproval: Int = 0,
)

@Serializable
data class MemoryAgentInteroperability(
    val agent: String = "",
    val channel: String = "",
    val status: String = "",
    val verified: Boolean = false,
    val detail: String = "",
    @SerialName("project_space") val projectSpace: String? = null,
)

@Serializable
data class MemoryStatusResponse(
    @SerialName("backend_enabled") val backendEnabled: Boolean = false,
    val configured: Boolean = false,
    val environment: String = "",
    val connected: Boolean = false,
    @SerialName("circuit_open") val circuitOpen: Boolean = false,
    @SerialName("connection_status") val connectionStatus: String = "",
    @SerialName("active_project_space") val activeProjectSpace: String? = null,
    val detail: String? = null,
    @SerialName("last_retrieval_at") val lastRetrievalAt: String? = null,
    @SerialName("last_synced_at") val lastSyncedAt: String? = null,
    @SerialName("sync_counts") val syncCounts: MemorySyncCounts = MemorySyncCounts(),
    val scopes: Map<String, MemoryScopeConfig?> = emptyMap(),
    @SerialName("project_identity") val projectIdentity: JsonElement? = null,
    val interoperability: List<MemoryAgentInteroperability> = emptyList(),
)

@Serializable
data class MemoryScopeResponse(
    val scope: String = "",
    @SerialName("space_id") val spaceId: String? = null,
    val query: String = "",
    val briefing: String = "",
    val memories: List<MemoryItem> = emptyList(),
    val total: Int = 0,
    @SerialName("next_cursor") val nextCursor: Int? = null,
    val degraded: Boolean = false,
    val error: String? = null,
)

@Serializable
data class MemoryItem(
    val id: Long = 0,
    val scope: String = "repository",
    @SerialName("space_id") val spaceId: String? = null,
    val text: String = "",
    val kind: String = "",
    val about: String? = null,
    val status: String = "",
    @SerialName("learned_at") val learnedAt: String? = null,
    @SerialName("said_at") val saidAt: String? = null,
    @SerialName("source_title") val sourceTitle: String? = null,
    val labels: Map<String, String> = emptyMap(),
)

@Serializable
data class NotificationItem(
    val id: String = "",
    @SerialName("workspace_id") val workspaceId: String? = null,
    val title: String = "",
    val message: String = "",
    val severity: String = "info",
    @SerialName("event_type") val eventType: String = "",
    @SerialName("metadata_json") val metadataJson: JsonElement? = null,
    @SerialName("is_read") val isRead: Boolean = false,
    @SerialName("read_at") val readAt: String? = null,
    @SerialName("created_at") val createdAt: String? = null,
    @SerialName("repo_id") val repoId: String? = null,
)

@Serializable
data class NotificationsResponse(
    val items: List<NotificationItem> = emptyList(),
    @SerialName("unread_count") val unreadCount: Int = 0,
    @SerialName("email_configured") val emailConfigured: Boolean = false,
)

@Serializable
data class TriggerScanRequest(
    val branch: String? = null,
)

// ---------------------------------------------------------------------------
// Settings, Preferences, Sessions, Notifications, Audit, Exports, Devices
// ---------------------------------------------------------------------------

@Serializable
data class ProfileUpdateRequest(
    @SerialName("display_name") val displayName: String,
    @SerialName("avatar_url") val avatarUrl: String? = null,
)

@Serializable
data class AccountDeleteRequest(
    val confirmation: String,
)

@Serializable
data class ActionResponse(
    val status: String? = null,
    @SerialName("session_id") val sessionId: String? = null,
    val revoked: Boolean? = null,
    @SerialName("revoked_count") val revokedCount: Int = 0,
    @SerialName("sessions_revoked") val sessionsRevoked: Int = 0,
    @SerialName("orion_sessions_revoked") val orionSessionsRevoked: Boolean = false,
    @SerialName("provider_sessions_revoked") val providerSessionsRevoked: Boolean = false,
    val notice: String? = null,
    @SerialName("archived_count") val archivedCount: Int = 0,
    @SerialName("deleted_count") val deletedCount: Int = 0,
    @SerialName("marked_read") val markedRead: Int = 0,
)

@Serializable
data class AuthSessionItem(
    val id: String = "",
    val method: String = "",
    @SerialName("user_agent") val userAgent: String? = null,
    @SerialName("ip_address") val ipAddress: String? = null,
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("last_seen_at") val lastSeenAt: String = "",
    @SerialName("expires_at") val expiresAt: String = "",
    @SerialName("revoked_at") val revokedAt: String? = null,
    @SerialName("is_current") val isCurrent: Boolean = false,
)

@Serializable
data class PreferencesEnvelope(
    val scope: String = "",
    val version: Int = 1,
    val preferences: JsonObject = JsonObject(emptyMap()),
    @SerialName("updated_at") val updatedAt: String = "",
)

@Serializable
data class UpdatePreferencesRequest(
    val preferences: JsonObject,
    @SerialName("expected_version") val expectedVersion: Int? = null,
)

@Serializable
data class ShortcutsEnvelope(
    val version: Int = 1,
    val bindings: Map<String, String> = emptyMap(),
    val defaults: Map<String, String> = emptyMap(),
    @SerialName("updated_at") val updatedAt: String = "",
)

@Serializable
data class UpdateShortcutsRequest(
    val bindings: Map<String, String>,
    @SerialName("expected_version") val expectedVersion: Int? = null,
)

@Serializable
data class DeviceRegistrationRequest(
    @SerialName("device_name") val deviceName: String,
    val platform: String = "android",
    @SerialName("app_version") val appVersion: String = "1.0.0",
    val preferences: JsonObject = JsonObject(emptyMap()),
)

@Serializable
data class DeviceRegistrationItem(
    val id: String = "",
    @SerialName("device_id") val deviceId: String = "",
    @SerialName("device_name") val deviceName: String = "",
    val platform: String = "",
    @SerialName("app_version") val appVersion: String = "",
    val preferences: JsonObject = JsonObject(emptyMap()),
    @SerialName("last_seen_at") val lastSeenAt: String = "",
    @SerialName("created_at") val createdAt: String = "",
)

@Serializable
data class ExportCreateRequest(
    val kind: String,
    @SerialName("workspace_id") val workspaceId: String? = null,
)

@Serializable
data class ExportJobSummary(
    val id: String = "",
    val kind: String = "",
    val status: String = "",
    val sha256: String = "",
    @SerialName("size_bytes") val sizeBytes: Long = 0,
    @SerialName("created_at") val createdAt: String = "",
    @SerialName("completed_at") val completedAt: String? = null,
)

@Serializable
data class ExportDownloadResponse(
    val id: String = "",
    val kind: String = "",
    val sha256: String = "",
    @SerialName("created_at") val createdAt: String = "",
    val data: JsonElement? = null,
)

@Serializable
data class BulkSessionActionRequest(
    @SerialName("session_ids") val sessionIds: List<String> = emptyList(),
    @SerialName("all_sessions") val allSessions: Boolean = false,
    val confirmation: String? = null,
)

@Serializable
data class AuditEventRecord(
    val id: Long = 0,
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("repo_id") val repoId: String? = null,
    @SerialName("run_id") val runId: String? = null,
    @SerialName("actor_type") val actorType: String = "",
    @SerialName("actor_id") val actorId: String = "",
    val action: String = "",
    val decision: String = "",
    val metadata: JsonObject? = null,
    @SerialName("occurred_at") val occurredAt: String = "",
)

@Serializable
data class AuditExportResponse(
    @SerialName("exported_at") val exportedAt: String = "",
    @SerialName("exported_by") val exportedBy: String = "",
    val count: Int = 0,
    val events: List<AuditEventRecord> = emptyList(),
)

@Serializable
data class UsageSummary(
    @SerialName("billing_configured") val billingConfigured: Boolean = false,
    val plan: String? = null,
    @SerialName("tasks_total") val tasksTotal: Int = 0,
    @SerialName("runs_total") val runsTotal: Int = 0,
    @SerialName("security_scans_total") val securityScansTotal: Int = 0,
    @SerialName("sessions_total") val sessionsTotal: Int = 0,
    @SerialName("messages_total") val messagesTotal: Int = 0,
    @SerialName("measured_cost_usd") val measuredCostUsd: Double = 0.0,
    @SerialName("token_usage_tracked") val tokenUsageTracked: Boolean = false,
    @SerialName("budget_limit_usd") val budgetLimitUsd: Double? = null,
    val notice: String = "",
)

@Serializable
data class MonitoringEnrollmentRequest(
    val enabled: Boolean,
    @SerialName("auto_repair") val autoRepair: Boolean = false,
    @SerialName("scan_frequency") val scanFrequency: String = "hourly",
    @SerialName("monitored_branches") val monitoredBranches: List<String> = listOf("main"),
    @SerialName("active_scanners") val activeScanners: List<String> = listOf("sast", "sca", "secrets", "workflows"),
)

@Serializable
data class MonitoringEnrollmentResponse(
    @SerialName("repo_id") val repoId: String = "",
    @SerialName("monitoring_enabled") val monitoringEnabled: Boolean = false,
    val config: JsonElement? = null,
    @SerialName("baseline_jobs") val baselineJobs: List<JsonElement> = emptyList(),
    val execution: String = "",
)

@Serializable
data class RepoSecurityOverview(
    @SerialName("monitoring_enabled") val monitoringEnabled: Boolean = false,
    @SerialName("monitoring_config") val monitoringConfig: JsonElement? = null,
    @SerialName("total_open_findings") val totalOpenFindings: Int = 0,
    @SerialName("critical_count") val criticalCount: Int = 0,
    @SerialName("high_count") val highCount: Int = 0,
    @SerialName("medium_count") val mediumCount: Int = 0,
    @SerialName("low_count") val lowCount: Int = 0,
)

// Memory settings
@Serializable
data class MemoryScopeConfig(
    val scope: String = "",
    @SerialName("owner_id") val ownerId: String = "",
    @SerialName("space_id") val spaceId: String = "",
    val enabled: Boolean = true,
    @SerialName("auto_retrieve") val autoRetrieve: Boolean = true,
    @SerialName("auto_save") val autoSave: Boolean = true,
    @SerialName("approval_policy") val approvalPolicy: String = "auto_verified_only",
    @SerialName("retention_days") val retentionDays: Int? = null,
    @SerialName("last_retrieval_at") val lastRetrievalAt: String? = null,
    @SerialName("last_synced_at") val lastSyncedAt: String? = null,
    @SerialName("deletion_pending") val deletionPending: Boolean = false,
    @SerialName("deletion_error") val deletionError: String? = null,
    @SerialName("project_identity") val projectIdentity: JsonElement? = null,
)

@Serializable
data class MemorySettingsResponse(
    @SerialName("backend_enabled") val backendEnabled: Boolean = false,
    val configured: Boolean = false,
    val environment: String = "",
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("repo_id") val repoId: String? = null,
    val scopes: Map<String, MemoryScopeConfig?> = emptyMap(),
)

@Serializable
data class MemoryScopePatchRequest(
    val scope: String,
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("repo_id") val repoId: String? = null,
    val enabled: Boolean? = null,
    @SerialName("auto_retrieve") val autoRetrieve: Boolean? = null,
    @SerialName("auto_save") val autoSave: Boolean? = null,
    @SerialName("approval_policy") val approvalPolicy: String? = null,
    @SerialName("retention_days") val retentionDays: Int? = null,
)

@Serializable
data class MemoryExportRequest(
    val scope: String,
    @SerialName("workspace_id") val workspaceId: String? = null,
    @SerialName("repo_id") val repoId: String? = null,
)

@Serializable
data class MemoryExportResponse(
    val scope: String = "",
    @SerialName("owner_id") val ownerId: String = "",
    @SerialName("exported_at") val exportedAt: String = "",
    val data: JsonElement? = null,
)
