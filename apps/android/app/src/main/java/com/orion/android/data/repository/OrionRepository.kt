package com.orion.android.data.repository

import com.orion.android.data.model.AccountProfileResponse
import com.orion.android.data.model.AccountDeleteRequest
import com.orion.android.data.model.ActionResponse
import com.orion.android.data.model.ApprovalDecisionRequest
import com.orion.android.data.model.ApprovalRequest
import com.orion.android.data.model.AuditEventRecord
import com.orion.android.data.model.AuditExportResponse
import com.orion.android.data.model.AuthSessionItem
import com.orion.android.data.model.BulkSessionActionRequest
import com.orion.android.data.model.ConfigureProviderRequest
import com.orion.android.data.model.CreateSessionRequest
import com.orion.android.data.model.CurrentUserResponse
import com.orion.android.data.model.DesktopPairingExchangeRequest
import com.orion.android.data.model.DesktopPairingInitiateRequest
import com.orion.android.data.model.DesktopPairingInitiateResponse
import com.orion.android.data.model.DevLoginRequest
import com.orion.android.data.model.DeviceRegistrationItem
import com.orion.android.data.model.DeviceRegistrationRequest
import com.orion.android.data.model.DiscoverModelsResponse
import com.orion.android.data.model.DraftPrDecisionRequest
import com.orion.android.data.model.ExportCreateRequest
import com.orion.android.data.model.ExportDownloadResponse
import com.orion.android.data.model.ExportJobSummary
import com.orion.android.data.model.FixVulnerabilitiesRequest
import com.orion.android.data.model.FixVulnerabilitiesResponse
import com.orion.android.data.model.GitHubConnectionSummary
import com.orion.android.data.model.GitHubHealth
import com.orion.android.data.model.GitHubOAuthStartResponse
import com.orion.android.data.model.HealthResponse
import com.orion.android.data.model.InstallationSummary
import com.orion.android.data.model.LoginResponse
import com.orion.android.data.model.MemoryExportRequest
import com.orion.android.data.model.MemoryExportResponse
import com.orion.android.data.model.MemoryScopeConfig
import com.orion.android.data.model.MemoryScopePatchRequest
import com.orion.android.data.model.MemoryScopeResponse
import com.orion.android.data.model.MemorySettingsResponse
import com.orion.android.data.model.MemoryStatusResponse
import com.orion.android.data.model.MessageResponse
import com.orion.android.data.model.MonitoringEnrollmentRequest
import com.orion.android.data.model.MonitoringEnrollmentResponse
import com.orion.android.data.model.MonitoringHealth
import com.orion.android.data.model.NotificationsResponse
import com.orion.android.data.model.PreferencesEnvelope
import com.orion.android.data.model.ProfileUpdateRequest
import com.orion.android.data.model.ProviderInfo
import com.orion.android.data.model.RepoSecurityOverview
import com.orion.android.data.model.RepositoryConsentInfo
import com.orion.android.data.model.SecurityFinding
import com.orion.android.data.model.SecurityOverview
import com.orion.android.data.model.SendMessageRequest
import com.orion.android.data.model.SessionResponse
import com.orion.android.data.model.ShortcutsEnvelope
import com.orion.android.data.model.StartInstallationSetupRequest
import com.orion.android.data.model.StartInstallationSetupResponse
import com.orion.android.data.model.SupabaseConfigResponse
import com.orion.android.data.model.SupabaseSyncRequest
import com.orion.android.data.model.SyncOwnedInstallationsRequest
import com.orion.android.data.model.TestConnectionRequest
import com.orion.android.data.model.TestConnectionResponse
import com.orion.android.data.model.TriggerScanRequest
import com.orion.android.data.model.UpdateAutomationRequest
import com.orion.android.data.model.UpdatePreferencesRequest
import com.orion.android.data.model.UpdateSessionRequest
import com.orion.android.data.model.UpdateShortcutsRequest
import com.orion.android.data.model.UsageSummary
import com.orion.android.data.network.OrionApiClient
import com.orion.android.data.network.OrionApiService
import com.orion.android.data.network.httpStatusCode
import com.orion.android.data.storage.OrionPreferences
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonObject

class OrionRepository(private val prefs: OrionPreferences) {

    @Volatile
    private var cachedBaseUrl: String = OrionPreferences.DEFAULT_BASE_URL

    @Volatile
    private var cachedToken: String = ""

    @Volatile
    private var api: OrionApiService = OrionApiClient.create(cachedBaseUrl) { cachedToken }

    suspend fun refreshClient() {
        val url = prefs.getBaseUrl()
        val token = prefs.getAccessToken()
        cachedToken = token
        if (url != cachedBaseUrl) {
            cachedBaseUrl = url
            api = OrionApiClient.create(url) { cachedToken }
        }
    }

    suspend fun healthLive(): HealthResponse {
        refreshClient()
        return api.healthLive()
    }

    suspend fun devLogin(displayName: String, githubUserId: Long = 100001L): LoginResponse {
        refreshClient()
        val resp = api.devLogin(
            DevLoginRequest(
                githubUserId = githubUserId,
                displayName = displayName.ifBlank { "ORION Mobile" },
            ),
        )
        val token = resp.sessionToken.orEmpty()
        if (token.isNotBlank()) {
            cachedToken = token
            prefs.setAuth(
                token = token,
                email = resp.user?.email.orEmpty(),
                name = resp.user?.displayName ?: displayName,
            )
        }
        return resp
    }

    suspend fun initiatePairing(challengeHex: String): DesktopPairingInitiateResponse {
        refreshClient()
        return retryTransient {
            api.initiatePairing(DesktopPairingInitiateRequest(clientChallenge = challengeHex))
        }
    }

    suspend fun exchangeDesktopPairing(
        pairingId: String,
        clientNonce: String,
        code: String,
        clientSecret: String,
    ): LoginResponse {
        refreshClient()
        val resp = retryTransient {
            api.exchangeDesktopPairing(
                DesktopPairingExchangeRequest(
                    pairingId = pairingId,
                    clientNonce = clientNonce,
                    code = code,
                    clientSecret = clientSecret,
                ),
            )
        }
        val sessionToken = resp.sessionToken.orEmpty()
        if (sessionToken.isNotBlank()) {
            cachedToken = sessionToken
            prefs.setGuestMode(false)
            prefs.setAuth(
                token = sessionToken,
                email = resp.user?.email.orEmpty(),
                name = resp.user?.displayName.orEmpty(),
            )
        }
        return resp
    }

    suspend fun fetchSupabaseConfig(): SupabaseConfigResponse = fetchSupabaseConfigFrom(prefs.getBaseUrl())

    suspend fun fetchSupabaseConfigFrom(baseUrl: String): SupabaseConfigResponse {
        refreshClient()
        val normalized = baseUrl.trim().trimEnd('/') + "/"
        val service = if (normalized == cachedBaseUrl.trimEnd('/') + "/") {
            api
        } else {
            OrionApiClient.create(normalized) { "" }
        }
        val cfg = service.supabaseConfig()
        if (cfg.supabaseUrl.isNotBlank() && cfg.supabaseAnonKey.isNotBlank() && !prefs.isSupabaseManual()) {
            prefs.setSupabaseConfig(cfg.supabaseUrl, cfg.supabaseAnonKey, manual = false)
        }
        return cfg
    }

    private suspend fun <T> retryTransient(
        maxAttempts: Int = 4,
        initialDelayMs: Long = 1500L,
        block: suspend () -> T,
    ): T {
        var lastError: Exception? = null
        for (attempt in 0 until maxAttempts) {
            try {
                return block()
            } catch (e: Exception) {
                lastError = e
                val code = e.httpStatusCode()
                val retriable = code == null || code == 408 || code == 429 || code in 500..599
                if (!retriable || attempt == maxAttempts - 1) break
                delay(initialDelayMs * (attempt + 1))
            }
        }
        throw lastError ?: IllegalStateException("Request failed")
    }

    suspend fun supabaseSync(accessToken: String): LoginResponse {
        refreshClient()
        val resp = api.supabaseSync(SupabaseSyncRequest(accessToken = accessToken))
        val sessionToken = resp.sessionToken.orEmpty()
        if (sessionToken.isNotBlank()) {
            cachedToken = sessionToken
            prefs.setGuestMode(false)
            prefs.setAuth(
                token = sessionToken,
                email = resp.user?.email.orEmpty(),
                name = resp.user?.displayName,
            )
        }
        return resp
    }

    suspend fun logout() {
        refreshClient()
        api.logout()
    }

    suspend fun me(): CurrentUserResponse {
        refreshClient()
        return retryTransient { api.me() }
    }

    suspend fun profile(): AccountProfileResponse {
        refreshClient()
        return retryTransient { api.userProfile() }
    }

    // Settings, profile, sessions, preferences
    suspend fun updateProfile(displayName: String, avatarUrl: String?): AccountProfileResponse {
        refreshClient()
        return api.updateProfile(ProfileUpdateRequest(displayName = displayName, avatarUrl = avatarUrl))
    }

    suspend fun deleteAccount(confirmation: String): ActionResponse {
        refreshClient()
        return api.deleteAccount(AccountDeleteRequest(confirmation = confirmation))
    }

    suspend fun listAuthSessions(): List<AuthSessionItem> {
        refreshClient()
        return retryTransient { api.listAuthSessions() }
    }

    suspend fun revokeAuthSession(sessionId: String): ActionResponse {
        refreshClient()
        return api.revokeAuthSession(sessionId)
    }

    suspend fun revokeOtherAuthSessions(): ActionResponse {
        refreshClient()
        return api.revokeOtherAuthSessions()
    }

    suspend fun revokeAllAuthSessions(): ActionResponse {
        refreshClient()
        return api.revokeAllAuthSessions()
    }

    suspend fun userPreferences(): PreferencesEnvelope {
        refreshClient()
        return retryTransient { api.userPreferences() }
    }

    suspend fun updateUserPreferences(preferences: JsonObject, expectedVersion: Int?): PreferencesEnvelope {
        refreshClient()
        return api.updateUserPreferences(UpdatePreferencesRequest(preferences = preferences, expectedVersion = expectedVersion))
    }

    suspend fun workspacePreferences(workspaceId: String): PreferencesEnvelope {
        refreshClient()
        return retryTransient { api.workspacePreferences(workspaceId) }
    }

    suspend fun updateWorkspacePreferences(
        workspaceId: String,
        preferences: JsonObject,
        expectedVersion: Int?,
    ): PreferencesEnvelope {
        refreshClient()
        return api.updateWorkspacePreferences(
            workspaceId,
            UpdatePreferencesRequest(preferences = preferences, expectedVersion = expectedVersion),
        )
    }

    suspend fun shortcuts(): ShortcutsEnvelope {
        refreshClient()
        return retryTransient { api.shortcuts() }
    }

    suspend fun updateShortcuts(bindings: Map<String, String>, expectedVersion: Int?): ShortcutsEnvelope {
        refreshClient()
        return api.updateShortcuts(UpdateShortcutsRequest(bindings = bindings, expectedVersion = expectedVersion))
    }

    suspend fun resetShortcuts(): ShortcutsEnvelope {
        refreshClient()
        return api.resetShortcuts()
    }

    suspend fun notificationPreferences(): PreferencesEnvelope {
        refreshClient()
        return retryTransient { api.notificationPreferences() }
    }

    suspend fun updateNotificationPreferences(preferences: JsonObject, expectedVersion: Int?): PreferencesEnvelope {
        refreshClient()
        return api.updateNotificationPreferences(
            UpdatePreferencesRequest(preferences = preferences, expectedVersion = expectedVersion),
        )
    }

    suspend fun listAuditEvents(
        repoId: String? = null,
        action: String? = null,
        decision: String? = null,
        limit: Int = 50,
    ): List<AuditEventRecord> {
        refreshClient()
        return retryTransient {
            api.listAuditEvents(
                repoId = repoId?.takeIf { it.isNotBlank() },
                action = action?.takeIf { it.isNotBlank() },
                decision = decision?.takeIf { it.isNotBlank() },
                limit = limit,
            )
        }
    }

    suspend fun exportAuditEvents(repoId: String? = null, action: String? = null): AuditExportResponse {
        refreshClient()
        return retryTransient {
            api.exportAuditEvents(repoId = repoId?.takeIf { it.isNotBlank() }, action = action?.takeIf { it.isNotBlank() })
        }
    }

    suspend fun listDataExports(): List<ExportJobSummary> {
        refreshClient()
        return retryTransient { api.listDataExports() }
    }

    suspend fun createDataExport(kind: String, workspaceId: String? = null): ExportJobSummary {
        refreshClient()
        return api.createDataExport(ExportCreateRequest(kind = kind, workspaceId = workspaceId))
    }

    suspend fun downloadDataExport(exportId: String): ExportDownloadResponse {
        refreshClient()
        return retryTransient { api.downloadDataExport(exportId) }
    }

    suspend fun archiveConversations(sessionIds: List<String>, allSessions: Boolean = false): ActionResponse {
        refreshClient()
        return api.archiveConversations(BulkSessionActionRequest(sessionIds = sessionIds, allSessions = allSessions))
    }

    suspend fun deleteConversations(
        sessionIds: List<String>,
        allSessions: Boolean = false,
        confirmation: String? = null,
    ): ActionResponse {
        refreshClient()
        return api.deleteConversations(
            BulkSessionActionRequest(sessionIds = sessionIds, allSessions = allSessions, confirmation = confirmation),
        )
    }

    suspend fun listDevices(): List<DeviceRegistrationItem> {
        refreshClient()
        return retryTransient { api.listDevices() }
    }

    suspend fun upsertDevice(deviceId: String, request: DeviceRegistrationRequest): DeviceRegistrationItem {
        refreshClient()
        return api.upsertDevice(deviceId, request)
    }

    suspend fun usageSummary(workspaceId: String? = null): UsageSummary {
        refreshClient()
        return retryTransient { api.usageSummary(workspaceId = workspaceId) }
    }

    suspend fun enrollMonitoring(repoId: String, request: MonitoringEnrollmentRequest): MonitoringEnrollmentResponse {
        refreshClient()
        return api.enrollMonitoring(repoId, request)
    }

    suspend fun repoSecurityOverview(repoId: String): RepoSecurityOverview {
        refreshClient()
        return retryTransient { api.repoSecurityOverview(repoId) }
    }

    suspend fun disableRepository(repoId: String) {
        refreshClient()
        api.disableRepository(repoId)
    }

    suspend fun memorySettings(workspaceId: String?, repoId: String?): MemorySettingsResponse {
        refreshClient()
        return retryTransient { api.memorySettings(workspaceId = workspaceId, repoId = repoId) }
    }

    suspend fun updateMemorySettings(request: MemoryScopePatchRequest): MemoryScopeConfig {
        refreshClient()
        return api.updateMemorySettings(request)
    }

    suspend fun exportMemory(request: MemoryExportRequest): MemoryExportResponse {
        refreshClient()
        return api.exportMemory(request)
    }

    // Sessions & Chat
    suspend fun listSessions(): List<SessionResponse> {
        refreshClient()
        return retryTransient { api.listSessions() }
    }

    suspend fun createSession(title: String, repoId: String?, model: String? = null): SessionResponse {
        refreshClient()
        return api.createSession(CreateSessionRequest(title = title, repoId = repoId, model = model ?: DEFAULT_MODEL))
    }

    suspend fun updateSession(sessionId: String, model: String): SessionResponse {
        refreshClient()
        return api.updateSession(sessionId, UpdateSessionRequest(model = model))
    }

    suspend fun deleteSession(sessionId: String) {
        refreshClient()
        api.deleteSession(sessionId)
    }

    suspend fun listMessages(sessionId: String): List<MessageResponse> {
        refreshClient()
        return retryTransient { api.listMessages(sessionId) }
    }

    suspend fun sendMessage(sessionId: String, content: String, model: String? = null): MessageResponse {
        refreshClient()
        return api.sendMessage(sessionId, SendMessageRequest(content = content, model = model))
    }

    suspend fun decideDraftPr(
        sessionId: String,
        messageId: String,
        decision: String,
        title: String? = null,
        body: String? = null,
    ): MessageResponse {
        refreshClient()
        return api.decideDraftPr(
            sessionId = sessionId,
            messageId = messageId,
            request = DraftPrDecisionRequest(decision = decision, title = title, body = body),
        )
    }

    suspend fun fixVulnerabilities(
        sessionId: String,
        messageId: String,
        model: String? = null,
    ): FixVulnerabilitiesResponse {
        refreshClient()
        return api.fixVulnerabilities(
            sessionId = sessionId,
            messageId = messageId,
            request = FixVulnerabilitiesRequest(model = model),
        )
    }

    // GitHub App & OAuth
    suspend fun githubHealth(): GitHubHealth {
        refreshClient()
        return retryTransient { api.githubHealth() }
    }

    suspend fun startGitHubOAuth(): GitHubOAuthStartResponse {
        refreshClient()
        return retryTransient { api.startGitHubOAuth(desktop = true) }
    }

    suspend fun listGitHubConnections(): List<GitHubConnectionSummary> {
        refreshClient()
        return retryTransient { api.listGitHubConnections() }
    }

    suspend fun disconnectGitHub(connectionId: String) {
        refreshClient()
        api.disconnectGitHub(connectionId)
    }

    suspend fun listInstallations(): List<InstallationSummary> {
        refreshClient()
        return retryTransient { api.listInstallations() }
    }

    suspend fun startInstallationSetup(workspaceId: String): StartInstallationSetupResponse {
        refreshClient()
        return api.startInstallationSetup(
            StartInstallationSetupRequest(workspaceId = workspaceId, desktop = true),
        )
    }

    suspend fun syncOwnedInstallations(workspaceId: String? = null) {
        refreshClient()
        api.syncOwnedInstallations(SyncOwnedInstallationsRequest(workspaceId = workspaceId))
    }

    // Repositories & automation
    suspend fun listRepositories(): List<RepositoryConsentInfo> {
        refreshClient()
        return retryTransient { api.listAutomationRepositories() }
    }

    suspend fun updateAutomation(repoId: String, request: UpdateAutomationRequest): RepositoryConsentInfo {
        refreshClient()
        return api.updateAutomation(repoId = repoId, request = request)
    }

    // AI Inference Providers
    suspend fun listProviders(workspaceId: String? = null): List<ProviderInfo> {
        refreshClient()
        return retryTransient { api.listProviders(workspaceId) }
    }

    suspend fun configureProvider(request: ConfigureProviderRequest) {
        refreshClient()
        api.configureProvider(request)
    }

    suspend fun testProvider(request: TestConnectionRequest): TestConnectionResponse {
        refreshClient()
        return api.testProvider(request)
    }

    suspend fun discoverModels(provider: String, workspaceId: String? = null): DiscoverModelsResponse {
        refreshClient()
        return api.discoverModels(provider = provider, workspaceId = workspaceId, forceRefresh = true)
    }

    suspend fun deleteProvider(provider: String, workspaceId: String? = null) {
        refreshClient()
        api.deleteProvider(provider = provider, workspaceId = workspaceId)
    }

    // Security
    suspend fun monitoringStatus(): MonitoringHealth {
        refreshClient()
        return retryTransient { api.monitoringStatus() }
    }

    suspend fun securityOverview(): SecurityOverview {
        refreshClient()
        return retryTransient { api.securityOverview() }
    }

    suspend fun repoFindings(repoId: String): List<SecurityFinding> {
        refreshClient()
        return retryTransient { api.repoFindings(repoId) }
    }

    suspend fun triggerScan(repoId: String, branch: String? = null) {
        refreshClient()
        api.triggerScan(repoId, TriggerScanRequest(branch = branch))
    }

    // Approvals
    suspend fun listApprovals(): List<ApprovalRequest> {
        refreshClient()
        return retryTransient { api.listApprovals() }
    }

    suspend fun decideApproval(
        id: String,
        decision: String,
        argumentHash: String? = null,
        reason: String? = null,
    ): ApprovalRequest {
        refreshClient()
        return api.decideApproval(
            id,
            ApprovalDecisionRequest(decision = decision, argumentHash = argumentHash, reason = reason),
        )
    }

    // Shared memory
    suspend fun memoryStatus(repoId: String?, workspaceId: String?): MemoryStatusResponse {
        refreshClient()
        return retryTransient { api.memoryStatus(repoId = repoId, workspaceId = workspaceId) }
    }

    suspend fun listMemory(
        scope: String,
        repoId: String?,
        workspaceId: String?,
        query: String?,
    ): MemoryScopeResponse {
        refreshClient()
        val q = query?.takeIf { it.isNotBlank() }
        return retryTransient {
            when (scope) {
                "workspace" -> api.workspaceMemory(workspaceId = workspaceId, query = q)
                "user" -> api.userMemory(query = q)
                else -> {
                    if (repoId.isNullOrBlank()) {
                        MemoryScopeResponse(
                            scope = "repository",
                            query = q.orEmpty(),
                            error = "Select a repository to inspect repository memory.",
                        )
                    } else {
                        api.repositoryMemory(repoId = repoId, workspaceId = workspaceId, query = q)
                    }
                }
            }
        }
    }

    // Notifications
    suspend fun listNotifications(unreadOnly: Boolean = false): NotificationsResponse {
        refreshClient()
        return retryTransient { api.listNotifications(unreadOnly = unreadOnly) }
    }

    suspend fun markNotificationRead(notificationId: String) {
        refreshClient()
        api.markNotificationRead(notificationId)
    }

    suspend fun markAllNotificationsRead() {
        refreshClient()
        api.markAllNotificationsRead()
    }

    companion object {
        const val DEFAULT_MODEL = "gemini:gemini-3.8-flash"
    }
}
