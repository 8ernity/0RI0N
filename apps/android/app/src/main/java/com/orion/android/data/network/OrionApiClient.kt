package com.orion.android.data.network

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
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.HTTP
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query
import java.util.concurrent.TimeUnit

interface OrionApiService {

    @GET("health/live")
    suspend fun healthLive(): HealthResponse

    @GET("auth/me")
    suspend fun me(): CurrentUserResponse

    @POST("auth/login/dev")
    suspend fun devLogin(@Body request: DevLoginRequest): LoginResponse

    @GET("auth/supabase/config")
    suspend fun supabaseConfig(): SupabaseConfigResponse

    @POST("auth/supabase/sync")
    suspend fun supabaseSync(@Body request: SupabaseSyncRequest): LoginResponse

    @POST("auth/logout")
    suspend fun logout()

    @POST("auth/desktop/pairing/initiate")
    suspend fun initiatePairing(@Body request: DesktopPairingInitiateRequest): DesktopPairingInitiateResponse

    @POST("auth/desktop/pairing/exchange")
    suspend fun exchangeDesktopPairing(@Body request: DesktopPairingExchangeRequest): LoginResponse

    @GET("api/v1/users/me/profile")
    suspend fun userProfile(): AccountProfileResponse

    @PATCH("api/v1/users/me/profile")
    suspend fun updateProfile(@Body request: ProfileUpdateRequest): AccountProfileResponse

    @HTTP(method = "DELETE", path = "api/v1/users/me/account", hasBody = true)
    suspend fun deleteAccount(@Body request: AccountDeleteRequest): ActionResponse

    @GET("api/v1/users/me/sessions")
    suspend fun listAuthSessions(): List<AuthSessionItem>

    @DELETE("api/v1/users/me/sessions/{sessionId}")
    suspend fun revokeAuthSession(@Path("sessionId") sessionId: String): ActionResponse

    @POST("api/v1/users/me/sessions/revoke-others")
    suspend fun revokeOtherAuthSessions(): ActionResponse

    @POST("api/v1/users/me/sessions/revoke-all")
    suspend fun revokeAllAuthSessions(): ActionResponse

    @GET("api/v1/users/me/preferences")
    suspend fun userPreferences(): PreferencesEnvelope

    @PATCH("api/v1/users/me/preferences")
    suspend fun updateUserPreferences(@Body request: UpdatePreferencesRequest): PreferencesEnvelope

    @GET("api/v1/workspaces/{workspaceId}/preferences")
    suspend fun workspacePreferences(@Path("workspaceId") workspaceId: String): PreferencesEnvelope

    @PATCH("api/v1/workspaces/{workspaceId}/preferences")
    suspend fun updateWorkspacePreferences(
        @Path("workspaceId") workspaceId: String,
        @Body request: UpdatePreferencesRequest,
    ): PreferencesEnvelope

    @GET("api/v1/users/me/shortcuts")
    suspend fun shortcuts(): ShortcutsEnvelope

    @PATCH("api/v1/users/me/shortcuts")
    suspend fun updateShortcuts(@Body request: UpdateShortcutsRequest): ShortcutsEnvelope

    @POST("api/v1/users/me/shortcuts/reset")
    suspend fun resetShortcuts(): ShortcutsEnvelope

    @GET("api/v1/notifications/preferences")
    suspend fun notificationPreferences(): PreferencesEnvelope

    @PATCH("api/v1/notifications/preferences")
    suspend fun updateNotificationPreferences(@Body request: UpdatePreferencesRequest): PreferencesEnvelope

    @GET("api/v1/audit-events")
    suspend fun listAuditEvents(
        @Query("repo_id") repoId: String? = null,
        @Query("action") action: String? = null,
        @Query("decision") decision: String? = null,
        @Query("limit") limit: Int = 50,
        @Query("offset") offset: Int = 0,
    ): List<AuditEventRecord>

    @GET("api/v1/audit-events/export")
    suspend fun exportAuditEvents(
        @Query("repo_id") repoId: String? = null,
        @Query("action") action: String? = null,
    ): AuditExportResponse

    @GET("api/v1/data/exports")
    suspend fun listDataExports(): List<ExportJobSummary>

    @POST("api/v1/data/exports")
    suspend fun createDataExport(@Body request: ExportCreateRequest): ExportJobSummary

    @GET("api/v1/data/exports/{exportId}")
    suspend fun downloadDataExport(@Path("exportId") exportId: String): ExportDownloadResponse

    @POST("api/v1/data/conversations/archive")
    suspend fun archiveConversations(@Body request: BulkSessionActionRequest): ActionResponse

    @POST("api/v1/data/conversations/delete")
    suspend fun deleteConversations(@Body request: BulkSessionActionRequest): ActionResponse

    @GET("api/v1/users/me/devices")
    suspend fun listDevices(): List<DeviceRegistrationItem>

    @PUT("api/v1/users/me/devices/{deviceId}")
    suspend fun upsertDevice(
        @Path("deviceId") deviceId: String,
        @Body request: DeviceRegistrationRequest,
    ): DeviceRegistrationItem

    @GET("api/v1/usage/summary")
    suspend fun usageSummary(@Query("workspace_id") workspaceId: String? = null): UsageSummary

    @POST("api/v1/repos/{repoId}/security/enroll")
    suspend fun enrollMonitoring(
        @Path("repoId") repoId: String,
        @Body request: MonitoringEnrollmentRequest,
    ): MonitoringEnrollmentResponse

    @GET("api/v1/repos/{repoId}/security/overview")
    suspend fun repoSecurityOverview(@Path("repoId") repoId: String): RepoSecurityOverview

    @POST("api/v1/repos/{repoId}/disable")
    suspend fun disableRepository(@Path("repoId") repoId: String): JsonElement

    @GET("api/v1/memory/settings")
    suspend fun memorySettings(
        @Query("workspace_id") workspaceId: String? = null,
        @Query("repo_id") repoId: String? = null,
    ): MemorySettingsResponse

    @PATCH("api/v1/memory/settings")
    suspend fun updateMemorySettings(@Body request: MemoryScopePatchRequest): MemoryScopeConfig

    @POST("api/v1/memory/export")
    suspend fun exportMemory(@Body request: MemoryExportRequest): MemoryExportResponse

    // Sessions & chat
    @GET("api/v1/sessions")
    suspend fun listSessions(): List<SessionResponse>

    @POST("api/v1/sessions")
    suspend fun createSession(@Body request: CreateSessionRequest): SessionResponse

    @PATCH("api/v1/sessions/{sessionId}")
    suspend fun updateSession(
        @Path("sessionId") sessionId: String,
        @Body request: UpdateSessionRequest,
    ): SessionResponse

    @DELETE("api/v1/sessions/{sessionId}")
    suspend fun deleteSession(@Path("sessionId") sessionId: String)

    @GET("api/v1/sessions/{sessionId}/messages")
    suspend fun listMessages(@Path("sessionId") sessionId: String): List<MessageResponse>

    @POST("api/v1/sessions/{sessionId}/messages")
    suspend fun sendMessage(
        @Path("sessionId") sessionId: String,
        @Body request: SendMessageRequest,
    ): MessageResponse

    @POST("api/v1/sessions/{sessionId}/messages/{messageId}/draft-pr")
    suspend fun decideDraftPr(
        @Path("sessionId") sessionId: String,
        @Path("messageId") messageId: String,
        @Body request: DraftPrDecisionRequest,
    ): MessageResponse

    @POST("api/v1/sessions/{sessionId}/messages/{messageId}/fix-vulnerabilities")
    suspend fun fixVulnerabilities(
        @Path("sessionId") sessionId: String,
        @Path("messageId") messageId: String,
        @Body request: FixVulnerabilitiesRequest = FixVulnerabilitiesRequest(),
    ): FixVulnerabilitiesResponse

    // GitHub App & OAuth
    @GET("api/v1/github/health")
    suspend fun githubHealth(): GitHubHealth

    @GET("api/v1/auth/github/start")
    suspend fun startGitHubOAuth(@Query("desktop") desktop: Boolean = true): GitHubOAuthStartResponse

    @GET("api/v1/github/connections")
    suspend fun listGitHubConnections(): List<GitHubConnectionSummary>

    @POST("api/v1/github/connections/{connectionId}/disconnect")
    suspend fun disconnectGitHub(@Path("connectionId") connectionId: String)

    @GET("api/v1/github/installations")
    suspend fun listInstallations(): List<InstallationSummary>

    @POST("api/v1/github/installations/start")
    suspend fun startInstallationSetup(
        @Body request: StartInstallationSetupRequest,
    ): StartInstallationSetupResponse

    @POST("api/v1/github/installations/sync-owned")
    suspend fun syncOwnedInstallations(
        @Body request: SyncOwnedInstallationsRequest = SyncOwnedInstallationsRequest(),
    )

    // Repositories & automation
    @GET("api/v1/automation/repositories")
    suspend fun listAutomationRepositories(): List<RepositoryConsentInfo>

    @PATCH("api/v1/repos/{repoId}/automation")
    suspend fun updateAutomation(
        @Path("repoId") repoId: String,
        @Body request: UpdateAutomationRequest,
    ): RepositoryConsentInfo

    // AI Inference Providers
    @GET("api/v1/models")
    suspend fun listProviders(@Query("workspace_id") workspaceId: String? = null): List<ProviderInfo>

    @POST("api/v1/models/configure")
    suspend fun configureProvider(@Body request: ConfigureProviderRequest)

    @POST("api/v1/models/test")
    suspend fun testProvider(@Body request: TestConnectionRequest): TestConnectionResponse

    @POST("api/v1/models/{provider}/discover")
    suspend fun discoverModels(
        @Path("provider") provider: String,
        @Query("workspace_id") workspaceId: String? = null,
        @Query("force_refresh") forceRefresh: Boolean = true,
    ): DiscoverModelsResponse

    @DELETE("api/v1/models/{provider}")
    suspend fun deleteProvider(
        @Path("provider") provider: String,
        @Query("workspace_id") workspaceId: String? = null,
    )

    // Security monitoring & findings
    @GET("api/v1/security/monitoring/status")
    suspend fun monitoringStatus(): MonitoringHealth

    @GET("api/v1/security/overview")
    suspend fun securityOverview(): SecurityOverview

    @GET("api/v1/repos/{repoId}/security/findings")
    suspend fun repoFindings(@Path("repoId") repoId: String): List<SecurityFinding>

    @POST("api/v1/repos/{repoId}/security/scan")
    suspend fun triggerScan(
        @Path("repoId") repoId: String,
        @Body request: TriggerScanRequest = TriggerScanRequest(),
    )

    // Approvals (Draft PRs & decisions)
    @GET("api/v1/approvals")
    suspend fun listApprovals(): List<ApprovalRequest>

    @POST("api/v1/approvals/{approvalId}/decision")
    suspend fun decideApproval(
        @Path("approvalId") approvalId: String,
        @Body request: ApprovalDecisionRequest,
    ): ApprovalRequest

    // Shared memory (Geniffy)
    @GET("api/v1/memory/status")
    suspend fun memoryStatus(
        @Query("repo_id") repoId: String? = null,
        @Query("workspace_id") workspaceId: String? = null,
    ): MemoryStatusResponse

    @GET("api/v1/memory/repository")
    suspend fun repositoryMemory(
        @Query("repo_id") repoId: String,
        @Query("workspace_id") workspaceId: String? = null,
        @Query("q") query: String? = null,
    ): MemoryScopeResponse

    @GET("api/v1/memory/workspace")
    suspend fun workspaceMemory(
        @Query("workspace_id") workspaceId: String? = null,
        @Query("q") query: String? = null,
    ): MemoryScopeResponse

    @GET("api/v1/memory/user")
    suspend fun userMemory(@Query("q") query: String? = null): MemoryScopeResponse

    // Notifications
    @GET("api/v1/notifications")
    suspend fun listNotifications(
        @Query("unread_only") unreadOnly: Boolean = false,
        @Query("limit") limit: Int = 30,
    ): NotificationsResponse

    @POST("api/v1/notifications/{notificationId}/read")
    suspend fun markNotificationRead(@Path("notificationId") notificationId: String)

    @POST("api/v1/notifications/read-all")
    suspend fun markAllNotificationsRead()
}

object OrionApiClient {
    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    fun create(baseUrl: String, tokenProvider: () -> String): OrionApiService {
        val logging = HttpLoggingInterceptor().apply {
            level = HttpLoggingInterceptor.Level.BASIC
        }

        val okHttp = OkHttpClient.Builder()
            .connectTimeout(20, TimeUnit.SECONDS)
            // Agent turns run the LLM and tools synchronously inside POST .../messages.
            // Hosted cold starts plus tool loops can exceed a minute, so allow long turns
            // instead of aborting the client while the server finishes and saves the reply.
            .readTimeout(180, TimeUnit.SECONDS)
            .writeTimeout(60, TimeUnit.SECONDS)
            .callTimeout(0, TimeUnit.MILLISECONDS)
            .addInterceptor { chain ->
                val token = tokenProvider()
                val reqBuilder = chain.request().newBuilder()
                    .header("Accept", "application/json")
                if (token.isNotBlank()) {
                    reqBuilder.header("Authorization", "Bearer $token")
                }
                chain.proceed(reqBuilder.build())
            }
            .addInterceptor(logging)
            .build()

        val normalized = baseUrl.trim().trimEnd('/') + "/"
        return Retrofit.Builder()
            .baseUrl(normalized)
            .client(okHttp)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(OrionApiService::class.java)
    }
}
