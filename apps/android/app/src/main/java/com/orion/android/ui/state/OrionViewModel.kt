package com.orion.android.ui.state

import android.app.Application
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Environment
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.orion.android.BuildConfig
import com.orion.android.data.model.AccountProfileResponse
import com.orion.android.data.model.ActionResponse
import com.orion.android.data.model.ApprovalRequest
import com.orion.android.data.model.AuditEventRecord
import com.orion.android.data.model.AuditExportResponse
import com.orion.android.data.model.AuthSessionItem
import com.orion.android.data.model.ConfigureProviderRequest
import com.orion.android.data.model.DeviceRegistrationItem
import com.orion.android.data.model.DeviceRegistrationRequest
import com.orion.android.data.model.ExportDownloadResponse
import com.orion.android.data.model.ExportJobSummary
import com.orion.android.data.model.GitHubConnectionSummary
import com.orion.android.data.model.GitHubHealth
import com.orion.android.data.model.InstallationSummary
import com.orion.android.data.model.MemoryExportRequest
import com.orion.android.data.model.MemoryExportResponse
import com.orion.android.data.model.MemoryItem
import com.orion.android.data.model.MemoryScopeConfig
import com.orion.android.data.model.MemoryScopePatchRequest
import com.orion.android.data.model.MemorySettingsResponse
import com.orion.android.data.model.MemoryStatusResponse
import com.orion.android.data.model.MessageResponse
import com.orion.android.data.model.MonitoringEnrollmentRequest
import com.orion.android.data.model.MonitoringHealth
import com.orion.android.data.model.NotificationItem
import com.orion.android.data.model.PreferencesEnvelope
import com.orion.android.data.model.ProviderInfo
import com.orion.android.data.model.RepoSecurityOverview
import com.orion.android.data.model.RepositoryConsentInfo
import com.orion.android.data.model.SecurityFinding
import com.orion.android.data.model.SecurityOverview
import com.orion.android.data.model.SessionResponse
import com.orion.android.data.model.SettingsDefaults
import com.orion.android.data.model.ShortcutsEnvelope
import com.orion.android.data.model.SupabaseConfigResponse
import com.orion.android.data.model.TestConnectionRequest
import com.orion.android.data.model.UpdateAutomationRequest
import com.orion.android.data.model.UsageSummary
import com.orion.android.data.model.mergeWith
import com.orion.android.data.network.SupabaseAuthClient
import com.orion.android.data.network.friendlyMessage
import com.orion.android.data.network.httpStatusCode
import com.orion.android.data.repository.OrionRepository
import com.orion.android.data.storage.DeviceStorageStats
import com.orion.android.data.storage.LocalDeviceSettings
import com.orion.android.data.storage.OrionPreferences
import com.orion.android.data.storage.PendingPairing
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.ByteArrayOutputStream
import java.io.File
import java.net.URLEncoder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class OrionDestination(val label: String) {
    CHAT("Chat"),
    REPOS("Repos"),
    GITHUB("GitHub"),
    PROVIDERS("AI Models"),
    SECURITY("Security"),
    APPROVALS("Approvals"),
    NOTIFICATIONS("Notifications"),
    MEMORY("Memory"),
    AUTOMATIONS("Automations"),
    SETTINGS("Settings"),
}

data class OrionUiState(
    val destination: OrionDestination = OrionDestination.CHAT,
    val baseUrl: String = OrionPreferences.DEFAULT_BASE_URL,
    val isAuthenticated: Boolean = false,
    val guestMode: Boolean = false,
    val showLogin: Boolean = false,
    val supabaseUrl: String = "",
    val supabaseAnonKey: String = "",
    val supabaseManual: Boolean = false,
    val pairingPending: Boolean = false,
    val userEmail: String = "",
    val userName: String = "",
    val userWorkspaceId: String? = null,
    val profile: AccountProfileResponse? = null,
    val localAvatarPath: String? = null,
    val backendOnline: Boolean? = null,
    val statusMessage: String? = null,
    val errorMessage: String? = null,
    val isBusy: Boolean = false,

    val sessions: List<SessionResponse> = emptyList(),
    val chatHistoryLoading: Boolean = false,
    val chatHistoryError: String? = null,
    val activeSessionId: String? = null,
    val messages: List<MessageResponse> = emptyList(),
    val composerText: String = "",
    val isSending: Boolean = false,
    val draftPrBusyMessageId: String? = null,
    val fixingAlertMessageId: String? = null,

    // Repositories & GitHub App
    val repos: List<RepositoryConsentInfo> = emptyList(),
    val selectedRepoId: String? = null,
    val selectedRepoName: String? = null,
    val selectedModel: String = "",
    val githubHealth: GitHubHealth? = null,
    val githubConnections: List<GitHubConnectionSummary> = emptyList(),
    val installations: List<InstallationSummary> = emptyList(),
    val githubLoading: Boolean = false,
    val githubError: String? = null,

    // AI Inference Providers
    val providers: List<ProviderInfo> = emptyList(),
    val testingProvider: String? = null,

    val bannerDismissed: Boolean = false,
    val dailyAlertsEnabled: Boolean = true,

    val monitoringHealth: MonitoringHealth? = null,
    val securityOverview: SecurityOverview = SecurityOverview(),
    val findings: List<SecurityFinding> = emptyList(),

    val approvals: List<ApprovalRequest> = emptyList(),

    val memoryStatus: MemoryStatusResponse? = null,
    val memoryScope: String = "repository",
    val memoryQuery: String = "",
    val memoryItems: List<MemoryItem> = emptyList(),
    val memoryBriefing: String = "",
    val memoryError: String? = null,
    val memoryLoading: Boolean = false,

    val notifications: List<NotificationItem> = emptyList(),
    val unreadNotifications: Int = 0,
    val notificationsLoading: Boolean = false,

    // Settings & account controls
    val authSessions: List<AuthSessionItem> = emptyList(),
    val sessionsLoading: Boolean = false,
    val userPreferences: PreferencesEnvelope? = null,
    val workspacePreferences: PreferencesEnvelope? = null,
    val shortcuts: ShortcutsEnvelope? = null,
    val notificationPreferences: PreferencesEnvelope? = null,
    val auditEvents: List<AuditEventRecord> = emptyList(),
    val auditExport: AuditExportResponse? = null,
    val auditLoading: Boolean = false,
    val dataExports: List<ExportJobSummary> = emptyList(),
    val devices: List<DeviceRegistrationItem> = emptyList(),
    val usageSummary: UsageSummary? = null,
    val usageLoading: Boolean = false,
    val monitoringOverview: RepoSecurityOverview? = null,
    val memorySettings: MemorySettingsResponse? = null,
    val localDevice: LocalDeviceSettings = LocalDeviceSettings(),
    val storageStats: DeviceStorageStats = DeviceStorageStats(),
    val appearance: JsonObject = SettingsDefaults.appearance(),
    val settingsBusy: String? = null,
    val settingsNotice: String? = null,
    val settingsError: String? = null,
) {
    val userInitials: String
        get() {
            val source = userName.ifBlank { userEmail }.trim()
            if (source.isBlank()) return "OR"
            val parts = source.split(" ", ".", "_", "@").filter { it.isNotBlank() }
            return parts.take(2).joinToString("") { it.first().uppercaseChar().toString() }
                .ifBlank { source.take(2).uppercase() }
        }

    val activeWorkspaceId: String?
        get() = userWorkspaceId
            ?: repos.firstOrNull { it.id == selectedRepoId }?.workspaceId
            ?: repos.firstOrNull()?.workspaceId
            ?: installations.firstOrNull()?.workspaceId
            ?: sessions.firstOrNull()?.workspaceId

    val avatarSource: String?
        get() = localAvatarPath?.takeIf { it.isNotBlank() }
            ?: profile?.avatarUrl?.takeIf { it.isNotBlank() }
}

class OrionViewModel(application: Application) : AndroidViewModel(application) {

    private val appContext = application.applicationContext
    private val prefs = OrionPreferences(application)
    private val repo = OrionRepository(prefs)

    private val _ui = MutableStateFlow(OrionUiState())
    val ui: StateFlow<OrionUiState> = _ui.asStateFlow()

    init {
        viewModelScope.launch {
            val baseUrl = prefs.baseUrlFlow.first()
            val token = prefs.accessTokenFlow.first()
            val email = prefs.userEmailFlow.first()
            val name = prefs.userNameFlow.first()
            val repoId = prefs.selectedRepoIdFlow.first()
            val repoName = prefs.selectedRepoNameFlow.first()
            val selectedModel = prefs.selectedModelFlow.first()
            val dismissed = prefs.bannerDismissedFlow.first()
            val dailyAlerts = prefs.dailyAlertsEnabledFlow.first()
            val guest = prefs.guestModeFlow.first()
            val sbUrl = prefs.getSupabaseUrl()
            val sbKey = prefs.getSupabaseAnonKey()
            val sbManual = prefs.isSupabaseManual()
            val pendingPairing = prefs.getPendingPairing()
            val localAvatarPath = prefs.getLocalAvatarPath()
            val appearanceRaw = prefs.getAppearanceJson()
            val appearance = parseJsonObject(appearanceRaw) ?: SettingsDefaults.appearance()
            val localDevice = prefs.getDeviceSettings()
            val stats = computeStorageStats()

            _ui.update {
                it.copy(
                    baseUrl = baseUrl,
                    isAuthenticated = token.isNotBlank(),
                    guestMode = guest,
                    supabaseUrl = sbUrl,
                    supabaseAnonKey = sbKey,
                    supabaseManual = sbManual,
                    pairingPending = pendingPairing != null,
                    userEmail = email,
                    userName = name,
                    selectedRepoId = repoId,
                    selectedRepoName = repoName,
                    selectedModel = selectedModel,
                    localAvatarPath = localAvatarPath,
                    bannerDismissed = dismissed,
                    dailyAlertsEnabled = dailyAlerts,
                    appearance = appearance,
                    localDevice = localDevice,
                    storageStats = stats,
                )
            }
            checkHealth()
            if (token.isNotBlank()) {
                refreshAll()
            } else {
                refreshSupabaseConfig(showErrors = false)
            }
        }
    }

    fun navigate(destination: OrionDestination) {
        _ui.update { it.copy(destination = destination, errorMessage = null, statusMessage = null) }
        if (!_ui.value.isAuthenticated) return
        when (destination) {
            OrionDestination.GITHUB -> refreshGitHub()
            OrionDestination.PROVIDERS -> refreshProviders()
            OrionDestination.SECURITY -> refreshSecurity()
            OrionDestination.APPROVALS -> refreshApprovals()
            OrionDestination.MEMORY -> refreshMemory()
            OrionDestination.NOTIFICATIONS -> refreshNotifications()
            OrionDestination.REPOS, OrionDestination.AUTOMATIONS -> refreshRepos()
            OrionDestination.CHAT -> refreshSessions()
            OrionDestination.SETTINGS -> refreshSettings()
        }
    }

    fun setComposerText(text: String) {
        _ui.update { it.copy(composerText = text) }
    }

    fun clearBanner() {
        _ui.update { it.copy(bannerDismissed = true) }
        viewModelScope.launch { prefs.setBannerDismissed(true) }
    }

    fun clearMessages() {
        _ui.update { it.copy(errorMessage = null, statusMessage = null) }
    }

    fun checkHealth() {
        viewModelScope.launch {
            try {
                repo.healthLive()
                _ui.update { it.copy(backendOnline = true) }
            } catch (_: Exception) {
                _ui.update { it.copy(backendOnline = false) }
            }
        }
    }

    fun saveBaseUrl(url: String) {
        viewModelScope.launch {
            prefs.setBaseUrl(url)
            val saved = prefs.getBaseUrl()
            _ui.update { it.copy(baseUrl = saved, statusMessage = "Backend URL saved", supabaseManual = false) }
            checkHealth()
            if (!_ui.value.isAuthenticated && !prefs.isSupabaseManual()) {
                refreshSupabaseConfig(showErrors = false)
            }
        }
    }

    fun saveSupabaseConfig(url: String, anonKey: String) {
        val cleanUrl = normalizeSupabaseUrl(url)
        val cleanKey = anonKey.trim()
        if (cleanUrl.isBlank() || cleanKey.isBlank()) {
            _ui.update {
                it.copy(
                    errorMessage = "Enter both the Supabase project URL and the public anon key.",
                    statusMessage = null,
                )
            }
            return
        }
        if (!cleanUrl.startsWith("https://") && !cleanUrl.startsWith("http://")) {
            _ui.update {
                it.copy(
                    errorMessage = "Supabase URL must start with https:// (for example https://<project>.supabase.co).",
                    statusMessage = null,
                )
            }
            return
        }
        viewModelScope.launch {
            prefs.setSupabaseConfig(cleanUrl, cleanKey, manual = true)
            _ui.update {
                it.copy(
                    supabaseUrl = cleanUrl,
                    supabaseAnonKey = cleanKey,
                    supabaseManual = true,
                    errorMessage = null,
                    statusMessage = "Supabase settings saved on this device.",
                )
            }
        }
    }

    fun clearSupabaseConfig() {
        viewModelScope.launch {
            prefs.clearSupabaseManualConfig()
            _ui.update {
                it.copy(
                    supabaseUrl = "",
                    supabaseAnonKey = "",
                    supabaseManual = false,
                    statusMessage = "Cleared saved Supabase settings. Fetching from backend...",
                )
            }
            refreshSupabaseConfig(showErrors = true)
        }
    }

    fun signInWithToken(token: String, email: String) {
        viewModelScope.launch {
            val cleanToken = token.trim()
            if (cleanToken.isBlank()) {
                _ui.update { it.copy(errorMessage = "Please enter an access token.") }
                return@launch
            }
            prefs.setAuth(cleanToken, email.ifBlank { "user@orion.local" }, null)
            _ui.update {
                it.copy(
                    isBusy = true,
                    isAuthenticated = true,
                    userEmail = email.ifBlank { "user@orion.local" },
                    errorMessage = null,
                    statusMessage = null,
                )
            }
            try {
                val me = repo.me()
                val emailValue = me.email.orEmpty().ifBlank { email }
                val nameValue = me.displayName.ifBlank { emailValue }
                prefs.setAuth(cleanToken, emailValue, nameValue)
                prefs.setGuestMode(false)
                _ui.update {
                    it.copy(
                        isBusy = false,
                        isAuthenticated = true,
                        guestMode = false,
                        showLogin = false,
                        userEmail = emailValue,
                        userName = nameValue,
                        userWorkspaceId = me.workspaces.firstOrNull()?.workspaceId,
                        backendOnline = true,
                        statusMessage = "Signed in as $nameValue",
                    )
                }
                refreshAll()
            } catch (e: Exception) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "Token saved, but /auth/me failed: ${e.friendlyMessage()}",
                    )
                }
            }
        }
    }

    fun devSignIn(displayName: String) {
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null, statusMessage = null) }
            try {
                val resp = repo.devLogin(displayName = displayName.ifBlank { "ORION Mobile" })
                val token = resp.sessionToken.orEmpty()
                if (token.isNotBlank()) {
                    prefs.setGuestMode(false)
                }
                _ui.update {
                    it.copy(
                        isBusy = false,
                        isAuthenticated = token.isNotBlank(),
                        guestMode = if (token.isNotBlank()) false else it.guestMode,
                        showLogin = if (token.isNotBlank()) false else it.showLogin,
                        userEmail = resp.user?.email.orEmpty(),
                        userName = resp.user?.displayName ?: displayName,
                        userWorkspaceId = resp.user?.workspaces?.firstOrNull()?.workspaceId,
                        backendOnline = true,
                        statusMessage = if (token.isNotBlank()) "Signed in successfully" else "Server returned no session_token",
                    )
                }
                if (token.isNotBlank()) {
                    refreshAll()
                }
            } catch (e: Exception) {
                val message = if (e.httpStatusCode() == 403) {
                    "Dev sign-in is only available on a local backend (loopback). Use Google or email sign-in for the hosted backend."
                } else {
                    "Sign-in failed: ${e.friendlyMessage()}"
                }
                _ui.update { it.copy(isBusy = false, errorMessage = message) }
            }
        }
    }

    fun openLoginScreen() {
        _ui.update { it.copy(showLogin = true, errorMessage = null, statusMessage = null) }
        refreshSupabaseConfig(showErrors = false)
    }

    fun closeLoginScreen() {
        if (_ui.value.guestMode) {
            _ui.update { it.copy(showLogin = false, errorMessage = null, statusMessage = null) }
        }
    }

    fun continueAsGuest() {
        viewModelScope.launch { prefs.setGuestMode(true) }
        _ui.update {
            it.copy(
                guestMode = true,
                showLogin = false,
                destination = OrionDestination.CHAT,
                errorMessage = null,
                statusMessage = null,
            )
        }
    }

    fun openSettingsFromLogin() {
        viewModelScope.launch { prefs.setGuestMode(true) }
        _ui.update {
            it.copy(
                guestMode = true,
                showLogin = false,
                destination = OrionDestination.SETTINGS,
                errorMessage = null,
            )
        }
    }

    fun refreshSupabaseConfig(showErrors: Boolean = false) {
        viewModelScope.launch {
            if (prefs.isSupabaseManual()) {
                val manualUrl = prefs.getSupabaseUrl()
                val manualKey = prefs.getSupabaseAnonKey()
                if (manualUrl.isNotBlank() && manualKey.isNotBlank()) {
                    _ui.update {
                        it.copy(supabaseUrl = manualUrl, supabaseAnonKey = manualKey, supabaseManual = true)
                    }
                    return@launch
                }
            }
            try {
                val cfg = fetchSupabaseConfigWithRetry()
                if (cfg.supabaseUrl.isNotBlank() && cfg.supabaseAnonKey.isNotBlank()) {
                    _ui.update {
                        it.copy(
                            supabaseUrl = cfg.supabaseUrl,
                            supabaseAnonKey = cfg.supabaseAnonKey,
                            supabaseManual = false,
                        )
                    }
                } else if (showErrors) {
                    _ui.update {
                        it.copy(errorMessage = "This backend did not return a Supabase URL/key. Add them manually under Supabase settings.")
                    }
                }
            } catch (e: Exception) {
                val cachedUrl = _ui.value.supabaseUrl.ifBlank { prefs.getSupabaseUrl() }
                val cachedKey = _ui.value.supabaseAnonKey.ifBlank { prefs.getSupabaseAnonKey() }
                if (showErrors) {
                    val suffix = if (cachedUrl.isNotBlank() && cachedKey.isNotBlank()) {
                        " Using saved Supabase settings instead."
                    } else {
                        " Enter the Supabase URL and anon key under Supabase settings, or try again shortly."
                    }
                    _ui.update {
                        it.copy(errorMessage = "Could not load Supabase config: ${e.friendlyMessage()}.$suffix")
                    }
                }
            }
        }
    }

    private suspend fun fetchSupabaseConfigWithRetry(): SupabaseConfigResponse {
        val primary = prefs.getBaseUrl().trimEnd('/').ifBlank { OrionPreferences.DEFAULT_BASE_URL }
        val knownHosts = listOf(
            OrionPreferences.DEFAULT_BASE_URL,
            OrionPreferences.STAGING_BASE_URL,
        ).map { it.trimEnd('/') }
        // The hosted web and API services are the same ORION deployment family and
        // expose the same public Supabase client config. Falling back to the sibling
        // host keeps sign-in usable when one Render service is cold or rate-limited.
        val hosts = buildList {
            add(primary)
            if (primary in knownHosts) {
                knownHosts.forEach { if (it != primary) add(it) }
            }
        }

        var lastError: Exception? = null
        for (host in hosts) {
            for (attempt in 0 until 2) {
                try {
                    return repo.fetchSupabaseConfigFrom(host)
                } catch (e: Exception) {
                    lastError = e
                    val code = e.httpStatusCode()
                    val retriable = code == null || code == 408 || code == 429 || code in 500..599
                    if (!retriable || attempt == 1) break
                    delay(1200L * (attempt + 1))
                }
            }
        }
        throw lastError ?: IllegalStateException("Supabase config unavailable")
    }

    private suspend fun ensureSupabaseConfig(): Pair<String, String>? {
        var url = _ui.value.supabaseUrl.ifBlank { prefs.getSupabaseUrl() }
        var key = _ui.value.supabaseAnonKey.ifBlank { prefs.getSupabaseAnonKey() }
        val manual = _ui.value.supabaseManual || prefs.isSupabaseManual()
        if (manual && url.isNotBlank() && key.isNotBlank()) {
            return url to key
        }

        try {
            val cfg = fetchSupabaseConfigWithRetry()
            if (cfg.supabaseUrl.isNotBlank() && cfg.supabaseAnonKey.isNotBlank()) {
                url = cfg.supabaseUrl
                key = cfg.supabaseAnonKey
                _ui.update {
                    it.copy(
                        supabaseUrl = url,
                        supabaseAnonKey = key,
                        supabaseManual = false,
                    )
                }
                return url to key
            }
        } catch (e: Exception) {
            if (url.isBlank() || key.isBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "Could not load Supabase config from ${_ui.value.baseUrl.trimEnd('/')}: ${e.friendlyMessage()}. Tap \"Supabase settings\" below to enter your Supabase URL and anon key, or try again.",
                    )
                }
                return null
            }
            _ui.update {
                it.copy(
                    errorMessage = null,
                    statusMessage = "Backend config unavailable (${e.friendlyMessage()}). Using saved Supabase settings.",
                )
            }
        }

        if (url.isBlank() || key.isBlank()) {
            _ui.update {
                it.copy(
                    isBusy = false,
                    errorMessage = "Supabase is not configured on this device. Open \"Supabase settings\" and enter your project URL and anon key.",
                )
            }
            return null
        }
        _ui.update { it.copy(supabaseUrl = url, supabaseAnonKey = key) }
        return url to key
    }

    fun continueWithGoogleSupabase() {
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null, statusMessage = null) }
            val cfg = ensureSupabaseConfig() ?: return@launch
            try {
                val nonce = SupabaseAuthClient.generatePairingNonce()
                val challenge = SupabaseAuthClient.sha256Hex(nonce)
                val init = repo.initiatePairing(challenge)
                if (init.pairingId.isBlank() || init.clientSecret.isBlank()) {
                    _ui.update {
                        it.copy(
                            isBusy = false,
                            errorMessage = "Backend did not return a valid sign-in pairing. Try again.",
                        )
                    }
                    return@launch
                }
                prefs.setPendingPairing(init.pairingId, nonce, init.clientSecret)
                val base = prefs.getBaseUrl().trimEnd('/')
                val redirectTo = "$base/auth/callback?pairing_id=${URLEncoder.encode(init.pairingId, "UTF-8")}"
                val authUrl = SupabaseAuthClient.buildOAuthUrl(
                    supabaseUrl = cfg.first,
                    provider = "google",
                    redirectTo = redirectTo,
                )
                _ui.update { it.copy(pairingPending = true, isBusy = false) }
                openBrowserUrl(authUrl)
                _ui.update {
                    it.copy(
                        statusMessage = "Complete Google sign-in in your browser. If you're not returned to the app automatically, paste the one-time code shown in the browser into the Finish Google sign-in card.",
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "Google sign-in failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun signInWithSupabaseEmail(email: String, password: String, isSignUp: Boolean) {
        if (email.isBlank() || password.length < 6) {
            _ui.update { it.copy(errorMessage = "Enter a valid email and password (6+ chars).") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null, statusMessage = null) }
            val cfg = ensureSupabaseConfig() ?: return@launch
            val result = if (isSignUp) {
                SupabaseAuthClient.signUpWithEmail(cfg.first, cfg.second, email, password)
            } else {
                SupabaseAuthClient.signInWithPassword(cfg.first, cfg.second, email, password)
            }
            if (!result.error.isNullOrBlank()) {
                _ui.update { it.copy(isBusy = false, errorMessage = result.error) }
                return@launch
            }
            val token = result.accessToken
            if (token.isNullOrBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        statusMessage = result.message ?: "Check your email to confirm your account.",
                    )
                }
                return@launch
            }
            syncSupabaseAccessToken(token, result.refreshToken)
        }
    }

    fun handleAuthCallbackUri(uri: Uri?) {
        if (uri == null || uri.scheme != "orion") return
        val err = SupabaseAuthClient.extractAuthError(uri)
        if (!err.isNullOrBlank()) {
            _ui.update { it.copy(isBusy = false, errorMessage = err, showLogin = true) }
            return
        }
        val accessToken = SupabaseAuthClient.extractAccessToken(uri)
        if (!accessToken.isNullOrBlank()) {
            val refreshToken = SupabaseAuthClient.extractRefreshToken(uri)
            viewModelScope.launch {
                _ui.update { it.copy(isBusy = true, errorMessage = null, statusMessage = "Finishing sign-in...") }
                syncSupabaseAccessToken(accessToken, refreshToken)
            }
            return
        }
        val code = SupabaseAuthClient.extractCode(uri)
        if (code.isNullOrBlank()) {
            _ui.update {
                it.copy(
                    isBusy = false,
                    errorMessage = "Sign-in callback did not include a code or token. Tap Continue with Google to try again.",
                    showLogin = true,
                )
            }
            return
        }
        val state = SupabaseAuthClient.extractState(uri)
        viewModelScope.launch {
            _ui.update {
                it.copy(
                    isBusy = true,
                    errorMessage = null,
                    statusMessage = "Finishing sign-in...",
                    showLogin = true,
                )
            }
            val pending = prefs.getPendingPairing()
            if (pending != null && (state.isNullOrBlank() || state == pending.pairingId)) {
                completePairingInternal(code, pending)
                return@launch
            }
            if (!state.isNullOrBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        pairingPending = false,
                        errorMessage = "Sign-in session expired or does not match this device. Tap Continue with Google to try again.",
                    )
                }
                return@launch
            }
            // Legacy Supabase PKCE callback support.
            val cfg = ensureSupabaseConfig()
            if (cfg == null) {
                _ui.update { it.copy(showLogin = true) }
                return@launch
            }
            val verifier = prefs.getSupabaseCodeVerifier()
            if (verifier.isNullOrBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "Sign-in session expired. Tap Continue with Google to try again.",
                        showLogin = true,
                    )
                }
                return@launch
            }
            val result = SupabaseAuthClient.exchangeCodeForSession(cfg.first, cfg.second, code, verifier)
            if (!result.error.isNullOrBlank() || result.accessToken.isNullOrBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = result.error ?: "Could not finish Google sign-in. Please try again.",
                        showLogin = true,
                    )
                }
                return@launch
            }
            syncSupabaseAccessToken(result.accessToken, result.refreshToken)
        }
    }

    fun completePairingWithCode(code: String) {
        val clean = code.trim()
        if (clean.isBlank()) {
            _ui.update { it.copy(errorMessage = "Paste the one-time code shown in the browser.") }
            return
        }
        viewModelScope.launch {
            _ui.update {
                it.copy(
                    isBusy = true,
                    errorMessage = null,
                    statusMessage = "Verifying sign-in code...",
                    showLogin = true,
                )
            }
            val pending = prefs.getPendingPairing()
            if (pending == null) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        pairingPending = false,
                        errorMessage = "No pending Google sign-in found. Tap Continue with Google to start again.",
                    )
                }
                return@launch
            }
            completePairingInternal(clean, pending)
        }
    }

    private suspend fun completePairingInternal(code: String, pending: PendingPairing) {
        try {
            val resp = repo.exchangeDesktopPairing(
                pairingId = pending.pairingId,
                clientNonce = pending.clientNonce,
                code = code,
                clientSecret = pending.clientSecret,
            )
            val sessionToken = resp.sessionToken.orEmpty()
            if (sessionToken.isBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        errorMessage = "ORION did not return a session token. Tap Continue with Google to try again.",
                        showLogin = true,
                    )
                }
                return
            }
            prefs.clearPendingPairing()
            prefs.setSupabaseCodeVerifier(null)
            _ui.update {
                it.copy(
                    isBusy = false,
                    isAuthenticated = true,
                    guestMode = false,
                    showLogin = false,
                    pairingPending = false,
                    userEmail = resp.user?.email.orEmpty(),
                    userName = resp.user?.displayName.orEmpty(),
                    userWorkspaceId = resp.user?.workspaces?.firstOrNull()?.workspaceId,
                    backendOnline = true,
                    destination = OrionDestination.CHAT,
                    errorMessage = null,
                    statusMessage = "Signed in as ${resp.user?.displayName?.ifBlank { resp.user.email } ?: "ORION user"}",
                )
            }
            refreshAll()
        } catch (e: Exception) {
            val codeStatus = e.httpStatusCode()
            val detail = e.friendlyMessage()
            val expired = codeStatus in listOf(404, 409, 410) ||
                detail.contains("PAIRING_EXPIRED", ignoreCase = true) ||
                detail.contains("PAIRING_NOT_FOUND", ignoreCase = true) ||
                detail.contains("PAIRING_ALREADY_USED", ignoreCase = true) ||
                detail.contains("PAIRING_ALREADY_AUTHORIZED", ignoreCase = true)
            if (expired) {
                prefs.clearPendingPairing()
            }
            val stillPending = prefs.getPendingPairing() != null
            val message = when {
                expired -> "Sign-in code expired or was already used. Tap Continue with Google to try again."
                codeStatus == 400 || codeStatus == 403 ->
                    "That one-time code is not valid. Check the code shown in the browser and try again."
                else -> "Sign-in failed: $detail"
            }
            _ui.update {
                it.copy(
                    isBusy = false,
                    pairingPending = stillPending,
                    errorMessage = message,
                    showLogin = true,
                )
            }
        }
    }

    private suspend fun syncSupabaseAccessToken(accessToken: String, refreshToken: String? = null) {
        try {
            val resp = repo.supabaseSync(accessToken)
            val sessionToken = resp.sessionToken.orEmpty()
            if (sessionToken.isBlank()) {
                _ui.update {
                    it.copy(
                        isBusy = false,
                        isAuthenticated = false,
                        errorMessage = "Signed in with Supabase, but ORION did not return a session token. Try again.",
                        showLogin = true,
                    )
                }
                return
            }
            if (!refreshToken.isNullOrBlank()) {
                prefs.setSupabaseRefreshToken(refreshToken)
            }
            prefs.setSupabaseCodeVerifier(null)
            _ui.update {
                it.copy(
                    isBusy = false,
                    isAuthenticated = sessionToken.isNotBlank(),
                    guestMode = false,
                    showLogin = false,
                    userEmail = resp.user?.email.orEmpty(),
                    userName = resp.user?.displayName.orEmpty(),
                    userWorkspaceId = resp.user?.workspaces?.firstOrNull()?.workspaceId,
                    backendOnline = true,
                    destination = OrionDestination.CHAT,
                    statusMessage = "Signed in as ${resp.user?.displayName?.ifBlank { resp.user.email } ?: "ORION user"}",
                )
            }
            if (sessionToken.isNotBlank()) {
                refreshAll()
            }
        } catch (e: Exception) {
            _ui.update {
                it.copy(
                    isBusy = false,
                    errorMessage = "ORION session sync failed: ${e.friendlyMessage()}",
                    showLogin = true,
                )
            }
        }
    }

    fun signOut() {
        viewModelScope.launch {
            runCatching { repo.logout() }
            deleteLocalAvatarFile()
            prefs.clearAuth()
            prefs.setGuestMode(false)
            val baseUrl = prefs.getBaseUrl()
            val sbUrl = prefs.getSupabaseUrl()
            val sbKey = prefs.getSupabaseAnonKey()
            val sbManual = prefs.isSupabaseManual()
            val dismissed = prefs.bannerDismissedFlow.first()
            val dailyAlerts = prefs.dailyAlertsEnabledFlow.first()
            val previous = _ui.value
            _ui.value = OrionUiState(
                baseUrl = baseUrl,
                isAuthenticated = false,
                guestMode = false,
                showLogin = true,
                supabaseUrl = sbUrl,
                supabaseAnonKey = sbKey,
                supabaseManual = sbManual,
                bannerDismissed = dismissed,
                dailyAlertsEnabled = dailyAlerts,
                appearance = previous.appearance,
                localDevice = previous.localDevice,
                storageStats = previous.storageStats,
                backendOnline = true,
                statusMessage = "Signed out",
            )
            refreshSupabaseConfig(showErrors = false)
        }
    }

    fun setDailyAlertsEnabled(enabled: Boolean) {
        _ui.update { it.copy(dailyAlertsEnabled = enabled) }
        viewModelScope.launch { prefs.setDailyAlertsEnabled(enabled) }
    }

    fun selectRepo(repoItem: RepositoryConsentInfo) {
        viewModelScope.launch {
            val state = _ui.value
            val repoChanged = state.selectedRepoId != repoItem.id
            val hadActiveChat = !state.activeSessionId.isNullOrBlank() || state.messages.isNotEmpty()
            prefs.setSelectedRepo(repoItem.id, repoItem.fullName)
            _ui.update {
                it.copy(
                    selectedRepoId = repoItem.id,
                    selectedRepoName = repoItem.fullName,
                    // Changing the repository always starts a fresh chat; never mutate
                    // an existing conversation that is bound to the previous repo.
                    activeSessionId = if (repoChanged) null else it.activeSessionId,
                    messages = if (repoChanged) emptyList() else it.messages,
                    composerText = if (repoChanged) "" else it.composerText,
                    errorMessage = null,
                    statusMessage = if (repoChanged && hadActiveChat) {
                        "Active repo: ${repoItem.fullName} · started a new chat"
                    } else if (repoChanged) {
                        "Active repo: ${repoItem.fullName}"
                    } else {
                        "Active repo unchanged: ${repoItem.fullName}"
                    },
                )
            }
            if (_ui.value.isAuthenticated) {
                refreshSecurity()
                refreshMemory()
                refreshMonitoringOverview()
                refreshMemorySettings()
            }
        }
    }

    fun selectModel(fullModel: String) {
        val cleaned = fullModel.trim()
        if (cleaned.isBlank()) return
        _ui.update { it.copy(selectedModel = cleaned) }
        viewModelScope.launch {
            prefs.setSelectedModel(cleaned)
            val state = _ui.value
            val sessionId = state.activeSessionId?.takeIf { it.isNotBlank() }
            if (sessionId != null) {
                try {
                    val updated = repo.updateSession(sessionId, cleaned)
                    _ui.update { current ->
                        current.copy(
                            sessions = current.sessions.map { if (it.id == updated.id) updated else it },
                        )
                    }
                } catch (e: Exception) {
                    _ui.update {
                        it.copy(errorMessage = "Could not update chat model: ${e.friendlyMessage()}")
                    }
                    return@launch
                }
            }
            _ui.update { it.copy(statusMessage = "AI model: $cleaned") }
        }
    }

    fun startNewChat() {
        _ui.update {
            it.copy(
                destination = OrionDestination.CHAT,
                activeSessionId = null,
                messages = emptyList(),
                composerText = "",
                errorMessage = null,
                statusMessage = null,
            )
        }
    }

    fun openSession(session: SessionResponse) {
        _ui.update {
            it.copy(
                destination = OrionDestination.CHAT,
                activeSessionId = session.id,
                // An existing chat is bound to the repository and model it was created with.
                selectedRepoId = session.repoId ?: it.selectedRepoId,
                selectedRepoName = session.repoFullName ?: it.selectedRepoName,
                selectedModel = session.model.ifBlank { it.selectedModel },
                messages = emptyList(),
                errorMessage = null,
            )
        }
        viewModelScope.launch {
            if (!session.repoId.isNullOrBlank()) {
                prefs.setSelectedRepo(session.repoId, session.repoFullName)
            }
            if (session.model.isNotBlank()) {
                prefs.setSelectedModel(session.model)
            }
            try {
                val msgs = repo.listMessages(session.id)
                _ui.update { it.copy(messages = msgs) }
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Could not load messages: ${e.friendlyMessage()}") }
            }
        }
    }

    fun deleteSession(sessionId: String) {
        viewModelScope.launch {
            try {
                repo.deleteSession(sessionId)
                _ui.update { state ->
                    val wasActive = state.activeSessionId == sessionId
                    state.copy(
                        sessions = state.sessions.filterNot { it.id == sessionId },
                        activeSessionId = if (wasActive) null else state.activeSessionId,
                        messages = if (wasActive) emptyList() else state.messages,
                        statusMessage = "Chat deleted",
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Delete failed: ${e.friendlyMessage()}") }
            }
        }
    }

    private fun resolveModel(providers: List<ProviderInfo>): String {
        val selected = _ui.value.selectedModel.trim()
        if (selected.isNotBlank()) return selected
        val configured = providers.firstOrNull { it.hasApiKey && it.models.isNotEmpty() }
        return if (configured != null) {
            "${configured.name}:${configured.models.first()}"
        } else {
            OrionRepository.DEFAULT_MODEL
        }
    }

    fun sendPrompt(overrideText: String? = null) {
        val text = (overrideText ?: _ui.value.composerText).trim()
        if (text.isBlank()) return

        if (!_ui.value.isAuthenticated) {
            openLoginScreen()
            _ui.update { it.copy(errorMessage = "Sign in to chat with ORION.") }
            return
        }

        val optimistic = MessageResponse(
            id = "local-${System.currentTimeMillis()}",
            sessionId = _ui.value.activeSessionId.orEmpty(),
            role = "user",
            content = text,
        )
        val previousMessageIds = _ui.value.messages.map { it.id }.toSet()
        _ui.update {
            it.copy(
                destination = OrionDestination.CHAT,
                composerText = "",
                isSending = true,
                messages = it.messages + optimistic,
                errorMessage = null,
                statusMessage = null,
            )
        }

        viewModelScope.launch {
            var sessionId: String? = _ui.value.activeSessionId
            try {
                var providers = _ui.value.providers
                if (providers.isEmpty()) {
                    providers = runCatching { repo.listProviders(_ui.value.activeWorkspaceId) }
                        .getOrDefault(emptyList())
                    if (providers.isNotEmpty()) {
                        _ui.update { it.copy(providers = providers) }
                    }
                }
                val model = resolveModel(providers)
                if (_ui.value.selectedModel.isBlank()) {
                    _ui.update { it.copy(selectedModel = model) }
                    prefs.setSelectedModel(model)
                }
                var activeSessionId = _ui.value.activeSessionId
                if (activeSessionId.isNullOrBlank()) {
                    val created = repo.createSession(
                        title = text.take(40),
                        repoId = _ui.value.selectedRepoId,
                        model = model,
                    )
                    activeSessionId = created.id
                    sessionId = activeSessionId
                    _ui.update {
                        it.copy(
                            activeSessionId = created.id,
                            sessions = listOf(created) + it.sessions,
                        )
                    }
                }
                sessionId = activeSessionId
                val reply = repo.sendMessage(activeSessionId, text, model)
                val updated = runCatching { repo.listMessages(activeSessionId) }.getOrNull()
                _ui.update { state ->
                    val finalMessages = updated ?: state.messages
                        .filterNot { it.id == optimistic.id }
                        .plus(reply)
                    state.copy(
                        messages = finalMessages,
                        isSending = false,
                        errorMessage = null,
                    )
                }
            } catch (e: Exception) {
                // The backend can persist the assistant reply even when the client loses
                // the connection or times out. Reconcile before reporting an error.
                val recovered = sessionId?.let { id ->
                    runCatching { repo.listMessages(id) }.getOrNull()
                }
                val hasNewReply = recovered?.any { msg ->
                    msg.role.equals("assistant", ignoreCase = true) &&
                        msg.id !in previousMessageIds &&
                        msg.content.isNotBlank()
                } == true
                if (recovered != null && hasNewReply) {
                    _ui.update {
                        it.copy(
                            messages = recovered,
                            isSending = false,
                            errorMessage = null,
                        )
                    }
                } else {
                    _ui.update {
                        it.copy(
                            isSending = false,
                            errorMessage = "Failed to send message: ${e.friendlyMessage()}",
                        )
                    }
                }
            }
        }
    }

    fun decideDraftPr(messageId: String, decision: String, title: String? = null, body: String? = null) {
        val sessionId = _ui.value.activeSessionId
        if (sessionId.isNullOrBlank()) {
            _ui.update { it.copy(errorMessage = "Open the chat session again before deciding a Draft PR.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(draftPrBusyMessageId = messageId, errorMessage = null, statusMessage = null) }
            try {
                val updated = repo.decideDraftPr(sessionId, messageId, decision, title, body)
                _ui.update { state ->
                    state.copy(
                        messages = state.messages.map { if (it.id == messageId) updated else it },
                        draftPrBusyMessageId = null,
                        statusMessage = when (decision) {
                            "approve" -> "Draft PR approval processed"
                            else -> "Draft PR proposal rejected"
                        },
                    )
                }
            } catch (e: Exception) {
                _ui.update {
                    it.copy(
                        draftPrBusyMessageId = null,
                        errorMessage = "Draft PR decision failed: ${e.friendlyMessage()}",
                    )
                }
            }
        }
    }

    fun fixMonitoringAlert(messageId: String) {
        val sessionId = _ui.value.activeSessionId
        if (sessionId.isNullOrBlank()) {
            _ui.update { it.copy(errorMessage = "Open the chat session again before starting remediation.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(fixingAlertMessageId = messageId, errorMessage = null, statusMessage = null) }
            try {
                val model = resolveModel(_ui.value.providers)
                val res = repo.fixVulnerabilities(sessionId, messageId, model)
                val refreshed = runCatching { repo.listMessages(sessionId) }.getOrNull()
                _ui.update { state ->
                    if (refreshed != null) {
                        state.copy(
                            messages = refreshed,
                            fixingAlertMessageId = null,
                            statusMessage = "ORION finished remediation turn",
                        )
                    } else {
                        state.copy(
                            messages = state.messages.map { if (it.id == messageId) res.alertMessage ?: it else it } +
                                listOfNotNull(res.replyMessage),
                            fixingAlertMessageId = null,
                            statusMessage = "ORION finished remediation turn",
                        )
                    }
                }
            } catch (e: Exception) {
                _ui.update {
                    it.copy(
                        fixingAlertMessageId = null,
                        errorMessage = "Remediation failed: ${e.friendlyMessage()}",
                    )
                }
            }
        }
    }

    fun refreshAll() {
        refreshProfile()
        refreshSessions()
        refreshGitHub()
        refreshRepos()
        refreshProviders()
        refreshSecurity()
        refreshApprovals()
        refreshMemory()
        refreshNotifications()
    }

    fun refreshProfile() {
        viewModelScope.launch {
            try {
                val p = repo.profile()
                val emailValue = p.email.orEmpty().ifBlank { _ui.value.userEmail }
                val nameValue = p.displayName.ifBlank { _ui.value.userName }
                prefs.setAuth(
                    token = prefs.getAccessToken(),
                    email = emailValue,
                    name = nameValue,
                )
                _ui.update { state ->
                    state.copy(
                        profile = p,
                        userEmail = p.email.orEmpty().ifBlank { state.userEmail },
                        userName = p.displayName.ifBlank { state.userName },
                        userWorkspaceId = p.workspaces.firstOrNull()?.workspaceId ?: state.userWorkspaceId,
                    )
                }
            } catch (_: Exception) {
            }
        }
    }

    fun refreshSessions() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            _ui.update { it.copy(chatHistoryLoading = true, chatHistoryError = null) }
            try {
                val list = repo.listSessions()
                _ui.update {
                    it.copy(
                        sessions = list,
                        chatHistoryLoading = false,
                        chatHistoryError = null,
                    )
                }
            } catch (e: Exception) {
                _ui.update {
                    it.copy(
                        chatHistoryLoading = false,
                        chatHistoryError = e.friendlyMessage(),
                    )
                }
            }
        }
    }

    // --- GitHub App & OAuth ---
    fun refreshGitHub() {
        viewModelScope.launch {
            _ui.update { it.copy(githubLoading = true, githubError = null) }
            val healthResult = runCatching { repo.githubHealth() }
            val connectionsResult = runCatching { repo.listGitHubConnections() }
            val installationsResult = runCatching { repo.listInstallations() }
            val firstError = healthResult.exceptionOrNull()
                ?: connectionsResult.exceptionOrNull()
                ?: installationsResult.exceptionOrNull()
            _ui.update { state ->
                state.copy(
                    githubHealth = healthResult.getOrNull() ?: state.githubHealth,
                    githubConnections = connectionsResult.getOrNull() ?: state.githubConnections,
                    installations = installationsResult.getOrNull() ?: state.installations,
                    githubLoading = false,
                    githubError = firstError?.friendlyMessage(),
                    errorMessage = if (firstError == null) null else state.errorMessage,
                )
            }
        }
    }

    private fun requireAuth(action: String): Boolean {
        if (_ui.value.isAuthenticated) return true
        openLoginScreen()
        _ui.update { it.copy(errorMessage = "Sign in to $action.") }
        return false
    }

    fun connectGitHubOAuth() {
        if (!requireAuth("connect GitHub")) return
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null) }
            try {
                val resp = repo.startGitHubOAuth()
                openBrowserUrl(resp.authorizationUrl)
                _ui.update {
                    it.copy(
                        isBusy = false,
                        statusMessage = "Browser opened for GitHub authorization. Tap refresh after completing.",
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "GitHub OAuth failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun disconnectGitHub(connectionId: String) {
        viewModelScope.launch {
            try {
                repo.disconnectGitHub(connectionId)
                _ui.update { it.copy(statusMessage = "GitHub account disconnected") }
                refreshGitHub()
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Disconnect failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun installGitHubApp() {
        if (!requireAuth("install the GitHub App")) return
        val wsId = _ui.value.activeWorkspaceId
        if (wsId.isNullOrBlank()) {
            _ui.update { it.copy(errorMessage = "No workspace found yet. Connect GitHub OAuth or refresh your account first.") }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null) }
            try {
                val resp = repo.startInstallationSetup(wsId)
                openBrowserUrl(resp.installUrl)
                _ui.update {
                    it.copy(
                        isBusy = false,
                        statusMessage = "Opened GitHub App install page. Tap Sync Owned after installing.",
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "App install start failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun syncGitHubInstallations() {
        if (!requireAuth("sync installations")) return
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null) }
            try {
                repo.syncOwnedInstallations(_ui.value.activeWorkspaceId)
                _ui.update { it.copy(isBusy = false, statusMessage = "GitHub installations synced") }
                refreshGitHub()
                refreshRepos()
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "Sync failed: ${e.friendlyMessage()}") }
            }
        }
    }

    private fun openBrowserUrl(url: String) {
        if (url.isBlank()) return
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        appContext.startActivity(intent)
    }

    // --- Repositories & Consent ---
    fun refreshRepos() {
        viewModelScope.launch {
            try {
                val list = repo.listRepositories()
                val currentId = _ui.value.selectedRepoId
                val validCurrent = list.firstOrNull { it.id == currentId }
                val fallback = validCurrent ?: list.firstOrNull()
                val repoChanged = fallback != null && fallback.id != currentId
                if (fallback != null && (validCurrent == null || _ui.value.selectedRepoName != fallback.fullName)) {
                    prefs.setSelectedRepo(fallback.id, fallback.fullName)
                }
                _ui.update {
                    // If the previously selected repository disappeared and we were forced
                    // onto another repo, drop the active chat so it stays repo-bound.
                    val resetActive = repoChanged && !it.activeSessionId.isNullOrBlank()
                    it.copy(
                        repos = list,
                        selectedRepoId = fallback?.id,
                        selectedRepoName = fallback?.fullName ?: it.selectedRepoName,
                        activeSessionId = if (resetActive) null else it.activeSessionId,
                        messages = if (resetActive) emptyList() else it.messages,
                        statusMessage = if (resetActive) {
                            "Active repo changed to ${fallback?.fullName.orEmpty()} · started a new chat"
                        } else {
                            it.statusMessage
                        },
                    )
                }
            } catch (_: Exception) {
            }
        }
    }

    fun updateRepoAutomation(repoItem: RepositoryConsentInfo, request: UpdateAutomationRequest) {
        viewModelScope.launch {
            try {
                val updated = repo.updateAutomation(repoItem.id, request)
                _ui.update { state ->
                    state.copy(
                        repos = state.repos.map { if (it.id == updated.id) updated else it },
                        statusMessage = "Updated ${updated.fullName}",
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Automation update failed: ${e.friendlyMessage()}") }
            }
        }
    }

    // --- AI Inference Providers ---
    fun refreshProviders() {
        viewModelScope.launch {
            try {
                val list = repo.listProviders(_ui.value.activeWorkspaceId)
                _ui.update { it.copy(providers = list) }
            } catch (e: Exception) {
                // Provider catalog failures must not surface as a global error banner on
                // other screens (for example Chat) where a background refresh may race.
                if (_ui.value.destination == OrionDestination.PROVIDERS) {
                    _ui.update { it.copy(errorMessage = "Could not load AI providers: ${e.friendlyMessage()}") }
                }
            }
        }
    }

    fun configureProvider(provider: String, apiKey: String, baseUrl: String, accountId: String) {
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null) }
            try {
                repo.configureProvider(
                    ConfigureProviderRequest(
                        provider = provider,
                        apiKey = apiKey.trim(),
                        workspaceId = _ui.value.activeWorkspaceId,
                        baseUrl = baseUrl.trim().takeIf { it.isNotBlank() },
                        accountId = accountId.trim().takeIf { it.isNotBlank() },
                    ),
                )
                _ui.update { it.copy(isBusy = false, statusMessage = "$provider saved") }
                refreshProviders()
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "Save failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun testProvider(provider: String, apiKey: String = "", baseUrl: String = "", model: String? = null) {
        viewModelScope.launch {
            _ui.update { it.copy(testingProvider = provider, errorMessage = null, statusMessage = null) }
            try {
                val resp = repo.testProvider(
                    TestConnectionRequest(
                        provider = provider,
                        workspaceId = _ui.value.activeWorkspaceId,
                        model = model,
                        apiKey = apiKey.trim().takeIf { it.isNotBlank() },
                        baseUrl = baseUrl.trim().takeIf { it.isNotBlank() },
                    ),
                )
                _ui.update {
                    it.copy(
                        testingProvider = null,
                        statusMessage = if (resp.success) "$provider: ${resp.message}" else null,
                        errorMessage = if (!resp.success) "$provider: ${resp.message}" else null,
                    )
                }
                refreshProviders()
            } catch (e: Exception) {
                _ui.update { it.copy(testingProvider = null, errorMessage = "Test failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun discoverModels(provider: String) {
        viewModelScope.launch {
            _ui.update { it.copy(testingProvider = provider, errorMessage = null) }
            try {
                val resp = repo.discoverModels(provider, _ui.value.activeWorkspaceId)
                _ui.update {
                    it.copy(
                        testingProvider = null,
                        statusMessage = "$provider: discovered ${resp.models.size} models (${resp.source})",
                    )
                }
                refreshProviders()
            } catch (e: Exception) {
                _ui.update { it.copy(testingProvider = null, errorMessage = "Discover failed: ${e.friendlyMessage()}") }
            }
        }
    }

    fun removeProvider(provider: String) {
        viewModelScope.launch {
            try {
                repo.deleteProvider(provider, _ui.value.activeWorkspaceId)
                _ui.update { it.copy(statusMessage = "$provider removed") }
                refreshProviders()
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Remove failed: ${e.friendlyMessage()}") }
            }
        }
    }

    // --- Security ---
    fun refreshSecurity() {
        viewModelScope.launch {
            try {
                val health = repo.monitoringStatus()
                val overview = repo.securityOverview()
                val repoId = _ui.value.selectedRepoId
                val findings = if (!repoId.isNullOrBlank()) repo.repoFindings(repoId) else emptyList()
                _ui.update {
                    it.copy(
                        monitoringHealth = health,
                        securityOverview = overview,
                        findings = findings,
                    )
                }
            } catch (_: Exception) {
            }
        }
    }

    fun triggerScan() {
        val repoId = _ui.value.selectedRepoId ?: return
        viewModelScope.launch {
            _ui.update { it.copy(isBusy = true, errorMessage = null) }
            try {
                repo.triggerScan(repoId)
                _ui.update { it.copy(isBusy = false, statusMessage = "Security scan queued") }
                refreshSecurity()
            } catch (e: Exception) {
                _ui.update { it.copy(isBusy = false, errorMessage = "Scan failed: ${e.friendlyMessage()}") }
            }
        }
    }

    // --- Approvals ---
    fun refreshApprovals() {
        viewModelScope.launch {
            try {
                _ui.update { it.copy(approvals = repo.listApprovals()) }
            } catch (_: Exception) {
            }
        }
    }

    fun decideApproval(id: String, decision: String) {
        viewModelScope.launch {
            try {
                val req = _ui.value.approvals.firstOrNull { it.id == id }
                repo.decideApproval(
                    id = id,
                    decision = decision,
                    argumentHash = req?.argumentHash?.takeIf { it.isNotBlank() },
                )
                _ui.update { it.copy(statusMessage = "Approval $decision", errorMessage = null) }
                refreshApprovals()
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Decision failed: ${e.friendlyMessage()}") }
            }
        }
    }

    // --- Shared Memory ---
    fun setMemoryScope(scope: String) {
        _ui.update { it.copy(memoryScope = scope) }
        refreshMemory()
    }

    fun setMemoryQuery(query: String) {
        _ui.update { it.copy(memoryQuery = query) }
    }

    fun refreshMemory() {
        viewModelScope.launch {
            _ui.update { it.copy(memoryLoading = true, memoryError = null) }
            val state = _ui.value
            val repoId = state.selectedRepoId
            val workspaceId = state.activeWorkspaceId
            var status: MemoryStatusResponse? = null
            try {
                status = repo.memoryStatus(repoId, workspaceId)
            } catch (_: Exception) {
            }
            try {
                val result = repo.listMemory(
                    scope = state.memoryScope,
                    repoId = repoId,
                    workspaceId = workspaceId,
                    query = state.memoryQuery,
                )
                _ui.update {
                    it.copy(
                        memoryStatus = status ?: it.memoryStatus,
                        memoryItems = result.memories,
                        memoryBriefing = result.briefing,
                        memoryError = result.error,
                        memoryLoading = false,
                    )
                }
            } catch (e: Exception) {
                _ui.update {
                    it.copy(
                        memoryStatus = status ?: it.memoryStatus,
                        memoryItems = emptyList(),
                        memoryBriefing = "",
                        memoryError = e.friendlyMessage(),
                        memoryLoading = false,
                    )
                }
            }
        }
    }

    // --- Notifications ---
    fun refreshNotifications() {
        viewModelScope.launch {
            _ui.update { it.copy(notificationsLoading = true) }
            try {
                val resp = repo.listNotifications()
                _ui.update {
                    it.copy(
                        notifications = resp.items,
                        unreadNotifications = resp.unreadCount,
                        notificationsLoading = false,
                    )
                }
            } catch (_: Exception) {
                _ui.update { it.copy(notificationsLoading = false) }
            }
        }
    }

    fun markNotificationRead(notificationId: String) {
        val item = _ui.value.notifications.firstOrNull { it.id == notificationId } ?: return
        if (item.isRead) return
        viewModelScope.launch {
            try {
                repo.markNotificationRead(notificationId)
                _ui.update { state ->
                    val updated = state.notifications.map {
                        if (it.id == notificationId) it.copy(isRead = true) else it
                    }
                    state.copy(
                        notifications = updated,
                        unreadNotifications = maxOf(0, state.unreadNotifications - if (item.isRead) 0 else 1),
                    )
                }
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Could not mark notification read: ${e.friendlyMessage()}") }
            }
        }
    }

    fun markAllNotificationsRead() {
        viewModelScope.launch {
            try {
                repo.markAllNotificationsRead()
                _ui.update { state ->
                    state.copy(
                        notifications = state.notifications.map { it.copy(isRead = true) },
                        unreadNotifications = 0,
                    )
                }
                refreshNotifications()
            } catch (e: Exception) {
                _ui.update { it.copy(errorMessage = "Could not mark all read: ${e.friendlyMessage()}") }
            }
        }
    }

    // =====================================================================
    // Settings, Account, Preferences, and Data Controls
    // =====================================================================

    private val prettyJson = Json { prettyPrint = true; encodeDefaults = true }

    private fun parseJsonObject(raw: String?): JsonObject? {
        if (raw.isNullOrBlank()) return null
        return runCatching { Json.parseToJsonElement(raw) as? JsonObject }.getOrNull()
    }

    private fun settingsOk(message: String) {
        _ui.update { it.copy(settingsBusy = null, settingsNotice = message, settingsError = null) }
    }

    private fun settingsFail(prefix: String, error: Exception) {
        _ui.update {
            it.copy(
                settingsBusy = null,
                settingsError = "$prefix: ${error.friendlyMessage()}",
                settingsNotice = null,
            )
        }
    }

    private fun clearSettingsFeedback() {
        _ui.update { it.copy(settingsNotice = null, settingsError = null) }
    }

    private fun applyAppearanceLocally(appearance: JsonObject) {
        _ui.update { it.copy(appearance = appearance) }
        viewModelScope.launch { prefs.setAppearanceJson(appearance.toString()) }
    }

    fun refreshSettings() {
        checkHealth()
        refreshProfile()
        refreshGitHub()
        refreshProviders()
        refreshNotifications()
        refreshRepos()
        refreshSecurity()
        refreshStorageStats()
        if (_ui.value.isAuthenticated) {
            refreshAuthSessions()
            refreshUserPreferences()
            refreshWorkspacePreferences()
            refreshShortcuts()
            refreshNotificationPreferences()
            refreshUsage()
            refreshAuditEvents()
            refreshDataExports()
            refreshDevices()
            refreshMemorySettings()
            refreshMemory()
            refreshMonitoringOverview()
            refreshSessions()
        }
    }

    // --- Profile photo & account deletion ---
    fun setLocalAvatarFromUri(uri: Uri) {
        if (!stateAuthenticated()) return
        viewModelScope.launch {
            val previous = _ui.value.localAvatarPath
            _ui.update { it.copy(settingsBusy = "avatar", settingsError = null, settingsNotice = null) }
            val savedPath = saveAvatarImage(uri)
            if (savedPath != null) {
                prefs.setLocalAvatarPath(savedPath)
                if (!previous.isNullOrBlank() && previous != savedPath) {
                    runCatching { File(previous).delete() }
                }
                _ui.update {
                    it.copy(
                        localAvatarPath = savedPath,
                        settingsBusy = null,
                        settingsNotice = "Profile photo updated.",
                        settingsError = null,
                    )
                }
            } else {
                _ui.update {
                    it.copy(
                        settingsBusy = null,
                        settingsError = "Could not use that image. Choose another photo.",
                        settingsNotice = null,
                    )
                }
            }
        }
    }

    fun removeLocalAvatar() {
        viewModelScope.launch {
            val previous = _ui.value.localAvatarPath
            if (!previous.isNullOrBlank()) runCatching { File(previous).delete() }
            prefs.setLocalAvatarPath(null)
            _ui.update {
                it.copy(
                    localAvatarPath = null,
                    settingsNotice = "Custom photo removed.",
                    settingsError = null,
                )
            }
        }
    }

    private fun stateAuthenticated(): Boolean = _ui.value.isAuthenticated

    private fun deleteLocalAvatarFile() {
        val path = _ui.value.localAvatarPath
        if (!path.isNullOrBlank()) runCatching { File(path).delete() }
    }

    private suspend fun saveAvatarImage(uri: Uri): String? = withContext(Dispatchers.IO) {
        try {
            val resolver = appContext.contentResolver
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return@withContext null

            var sampleSize = 1
            while (bounds.outWidth / sampleSize > 1024 || bounds.outHeight / sampleSize > 1024) {
                sampleSize *= 2
            }
            val decodeOptions = BitmapFactory.Options().apply {
                inSampleSize = sampleSize
                inPreferredConfig = Bitmap.Config.ARGB_8888
            }
            val decoded = resolver.openInputStream(uri)?.use {
                BitmapFactory.decodeStream(it, null, decodeOptions)
            } ?: return@withContext null

            val side = minOf(decoded.width, decoded.height)
            val cropX = (decoded.width - side) / 2
            val cropY = (decoded.height - side) / 2
            val cropped = if (decoded.width == side && decoded.height == side) {
                decoded
            } else {
                Bitmap.createBitmap(decoded, cropX, cropY, side, side)
            }
            val scaled = Bitmap.createScaledBitmap(cropped, 512, 512, true)

            val encoded = ByteArrayOutputStream()
            var quality = 88
            scaled.compress(Bitmap.CompressFormat.JPEG, quality, encoded)
            while (encoded.size() > 300_000 && quality > 50) {
                encoded.reset()
                quality -= 8
                scaled.compress(Bitmap.CompressFormat.JPEG, quality, encoded)
            }

            val dir = File(appContext.filesDir, "profile").apply { mkdirs() }
            val file = File(dir, "avatar_${System.currentTimeMillis()}.jpg")
            file.outputStream().use { output -> output.write(encoded.toByteArray()) }

            if (scaled !== cropped) scaled.recycle()
            if (cropped !== decoded) cropped.recycle()
            decoded.recycle()
            file.absolutePath
        } catch (_: Exception) {
            null
        }
    }

    // --- Profile & Account deletion ---
    fun updateProfile(displayName: String, avatarUrl: String?) {
        if (!requireAuth("update your profile")) return
        val cleanName = displayName.trim()
        if (cleanName.isBlank()) {
            _ui.update { it.copy(settingsError = "Display name is required.", settingsNotice = null) }
            return
        }
        if (cleanName.length > 120) {
            _ui.update { it.copy(settingsError = "Display name must be 120 characters or fewer.", settingsNotice = null) }
            return
        }
        val cleanAvatar = avatarUrl?.trim()
        if (!cleanAvatar.isNullOrEmpty() && !cleanAvatar.startsWith("https://")) {
            _ui.update { it.copy(settingsError = "Avatar must be an https:// URL.", settingsNotice = null) }
            return
        }
        if ((cleanAvatar?.length ?: 0) > 1024) {
            _ui.update { it.copy(settingsError = "Avatar URL must be 1024 characters or fewer.", settingsNotice = null) }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "profile", settingsError = null, settingsNotice = null) }
            try {
                // null leaves the server avatar untouched; an empty string explicitly clears it.
                val updated = repo.updateProfile(cleanName, cleanAvatar)
                prefs.setAuth(
                    token = prefs.getAccessToken(),
                    email = updated.email.orEmpty().ifBlank { _ui.value.userEmail },
                    name = updated.displayName.ifBlank { cleanName },
                )
                _ui.update {
                    it.copy(
                        profile = updated,
                        userName = updated.displayName.ifBlank { cleanName },
                        userEmail = updated.email.orEmpty().ifBlank { it.userEmail },
                        settingsBusy = null,
                        settingsNotice = "Profile updated.",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Profile update failed", e)
            }
        }
    }

    fun deleteAccount(confirmation: String) {
        if (!requireAuth("delete your account")) return
        if (confirmation.trim() != "DELETE MY ACCOUNT") {
            _ui.update {
                it.copy(
                    settingsError = "Type 'DELETE MY ACCOUNT' exactly to confirm account deletion.",
                    settingsNotice = null,
                )
            }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "delete_account", settingsError = null, settingsNotice = null) }
            try {
                val result = repo.deleteAccount(confirmation.trim())
                deleteLocalAvatarFile()
                prefs.clearAuth()
                prefs.setGuestMode(false)
                _ui.value = OrionUiState(
                    baseUrl = prefs.getBaseUrl(),
                    isAuthenticated = false,
                    guestMode = false,
                    showLogin = true,
                    supabaseUrl = prefs.getSupabaseUrl(),
                    supabaseAnonKey = prefs.getSupabaseAnonKey(),
                    supabaseManual = prefs.isSupabaseManual(),
                    appearance = _ui.value.appearance,
                    localDevice = prefs.getDeviceSettings(),
                    storageStats = computeStorageStats(),
                    backendOnline = true,
                    statusMessage = "Account deleted (${result.sessionsRevoked} session(s) revoked).",
                )
                refreshSupabaseConfig(showErrors = false)
            } catch (e: Exception) {
                settingsFail("Account deletion failed", e)
            }
        }
    }

    // --- Active sessions ---
    fun refreshAuthSessions() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            _ui.update { it.copy(sessionsLoading = true) }
            try {
                val list = repo.listAuthSessions()
                _ui.update { it.copy(authSessions = list, sessionsLoading = false) }
            } catch (e: Exception) {
                _ui.update { it.copy(sessionsLoading = false) }
            }
        }
    }

    fun revokeAuthSession(sessionId: String) {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "session:$sessionId", settingsError = null, settingsNotice = null) }
            try {
                repo.revokeAuthSession(sessionId)
                _ui.update { state ->
                    state.copy(
                        authSessions = state.authSessions.filterNot { item -> item.id == sessionId },
                        settingsBusy = null,
                        settingsNotice = "Session revoked.",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Revoke failed", e)
            }
        }
    }

    fun revokeOtherAuthSessions() {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "sessions:others", settingsError = null, settingsNotice = null) }
            try {
                val res = repo.revokeOtherAuthSessions()
                _ui.update {
                    it.copy(
                        settingsBusy = null,
                        settingsNotice = res.notice?.takeIf { n -> n.isNotBlank() }
                            ?: "Revoked ${res.revokedCount} other session(s).",
                        settingsError = null,
                    )
                }
                refreshAuthSessions()
            } catch (e: Exception) {
                settingsFail("Revoke others failed", e)
            }
        }
    }

    fun revokeAllAuthSessions() {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "sessions:all", settingsError = null, settingsNotice = null) }
            try {
                val res = repo.revokeAllAuthSessions()
                deleteLocalAvatarFile()
                prefs.clearAuth()
                prefs.setGuestMode(false)
                _ui.value = OrionUiState(
                    baseUrl = prefs.getBaseUrl(),
                    isAuthenticated = false,
                    guestMode = false,
                    showLogin = true,
                    supabaseUrl = prefs.getSupabaseUrl(),
                    supabaseAnonKey = prefs.getSupabaseAnonKey(),
                    supabaseManual = prefs.isSupabaseManual(),
                    appearance = _ui.value.appearance,
                    localDevice = prefs.getDeviceSettings(),
                    storageStats = computeStorageStats(),
                    backendOnline = true,
                    statusMessage = res.notice?.takeIf { it.isNotBlank() }
                        ?: "Signed out of all sessions (${res.revokedCount} revoked).",
                )
                refreshSupabaseConfig(showErrors = false)
            } catch (e: Exception) {
                settingsFail("Sign out everywhere failed", e)
            }
        }
    }

    // --- User preferences ---
    fun refreshUserPreferences(showErrors: Boolean = false) {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                val envelope = repo.userPreferences()
                val updatedAppearance = envelope.preferences["appearance"] as? JsonObject
                _ui.update { state ->
                    state.copy(
                        userPreferences = envelope,
                        appearance = updatedAppearance ?: state.appearance,
                    )
                }
                updatedAppearance?.let { prefs.setAppearanceJson(it.toString()) }
            } catch (e: Exception) {
                if (showErrors) settingsFail("Could not load preferences", e)
            }
        }
    }

    fun updateUserPreferences(patch: JsonObject, successMessage: String) {
        val appearancePatch = patch["appearance"] as? JsonObject
        if (!_ui.value.isAuthenticated) {
            if (appearancePatch != null) {
                val current = _ui.value.appearance
                applyAppearanceLocally(current.mergeWith(appearancePatch))
                _ui.update {
                    it.copy(
                        settingsBusy = null,
                        settingsNotice = "Saved on this device. Sign in to sync preferences.",
                        settingsError = null,
                    )
                }
            } else {
                requireAuth("update preferences")
            }
            return
        }
        val previousAppearance = _ui.value.appearance
        if (appearancePatch != null) {
            applyAppearanceLocally(previousAppearance.mergeWith(appearancePatch))
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "preferences", settingsError = null, settingsNotice = null) }
            try {
                val envelope = repo.updateUserPreferences(patch, _ui.value.userPreferences?.version)
                val serverAppearance = envelope.preferences["appearance"] as? JsonObject
                _ui.update {
                    it.copy(
                        userPreferences = envelope,
                        appearance = serverAppearance ?: it.appearance,
                        settingsBusy = null,
                        settingsNotice = successMessage,
                        settingsError = null,
                    )
                }
                serverAppearance?.let { prefs.setAppearanceJson(it.toString()) }
            } catch (e: Exception) {
                if (e.httpStatusCode() == 409) {
                    if (appearancePatch != null) applyAppearanceLocally(previousAppearance)
                    settingsFail("Save conflict; refreshed preferences", e)
                    refreshUserPreferences()
                } else {
                    if (appearancePatch != null) applyAppearanceLocally(previousAppearance)
                    settingsFail("Save failed", e)
                }
            }
        }
    }

    // --- Workspace preferences ---
    fun refreshWorkspacePreferences(showErrors: Boolean = false) {
        if (!_ui.value.isAuthenticated) return
        val workspaceId = _ui.value.activeWorkspaceId ?: return
        viewModelScope.launch {
            try {
                val envelope = repo.workspacePreferences(workspaceId)
                _ui.update { it.copy(workspacePreferences = envelope) }
            } catch (e: Exception) {
                if (showErrors) settingsFail("Could not load workspace preferences", e)
            }
        }
    }

    fun updateWorkspacePreferences(patch: JsonObject, successMessage: String) {
        if (!requireAuth("update workspace preferences")) return
        val workspaceId = _ui.value.activeWorkspaceId
        if (workspaceId.isNullOrBlank()) {
            _ui.update {
                it.copy(
                    settingsError = "No workspace is available for this account yet.",
                    settingsNotice = null,
                )
            }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "workspace_preferences", settingsError = null, settingsNotice = null) }
            try {
                val envelope = repo.updateWorkspacePreferences(
                    workspaceId,
                    patch,
                    _ui.value.workspacePreferences?.version,
                )
                _ui.update {
                    it.copy(
                        workspacePreferences = envelope,
                        settingsBusy = null,
                        settingsNotice = successMessage,
                        settingsError = null,
                    )
                }
                refreshUsage()
            } catch (e: Exception) {
                if (e.httpStatusCode() == 409) {
                    settingsFail("Save conflict; refreshed workspace preferences", e)
                    refreshWorkspacePreferences()
                } else if (e.httpStatusCode() == 403) {
                    settingsFail("Workspace admin role required to change this setting", e)
                } else {
                    settingsFail("Save failed", e)
                }
            }
        }
    }

    // --- Shortcuts ---
    fun refreshShortcuts() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                _ui.update { it.copy(shortcuts = repo.shortcuts()) }
            } catch (_: Exception) {
            }
        }
    }

    fun updateShortcut(actionId: String, combo: String) {
        val clean = combo.trim()
        if (clean.isBlank()) {
            _ui.update { it.copy(settingsError = "Shortcut combination cannot be empty.", settingsNotice = null) }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "shortcut:$actionId", settingsError = null, settingsNotice = null) }
            try {
                val result = repo.updateShortcuts(mapOf(actionId to clean), _ui.value.shortcuts?.version)
                _ui.update {
                    it.copy(
                        shortcuts = result,
                        settingsBusy = null,
                        settingsNotice = "Shortcut updated to $clean.",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Shortcut update failed", e)
                if (e.httpStatusCode() == 409) refreshShortcuts()
            }
        }
    }

    fun resetShortcuts() {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "shortcuts:reset", settingsError = null, settingsNotice = null) }
            try {
                val result = repo.resetShortcuts()
                _ui.update {
                    it.copy(
                        shortcuts = result,
                        settingsBusy = null,
                        settingsNotice = "Restored default keyboard shortcuts.",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Reset shortcuts failed", e)
            }
        }
    }

    // --- Notification preferences ---
    fun refreshNotificationPreferences(showErrors: Boolean = false) {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                _ui.update { it.copy(notificationPreferences = repo.notificationPreferences()) }
            } catch (e: Exception) {
                if (showErrors) settingsFail("Could not load notification preferences", e)
            }
        }
    }

    fun updateNotificationPreferences(patch: JsonObject, successMessage: String) {
        if (!requireAuth("update notification preferences")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "notification_prefs", settingsError = null, settingsNotice = null) }
            try {
                val envelope = repo.updateNotificationPreferences(patch, _ui.value.notificationPreferences?.version)
                _ui.update {
                    it.copy(
                        notificationPreferences = envelope,
                        settingsBusy = null,
                        settingsNotice = successMessage,
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                if (e.httpStatusCode() == 409) {
                    settingsFail("Save conflict; refreshed notification preferences", e)
                    refreshNotificationPreferences()
                } else {
                    settingsFail("Notification preference update failed", e)
                }
            }
        }
    }

    // --- Audit logs ---
    fun refreshAuditEvents(repoId: String? = null, action: String? = null, decision: String? = null) {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            _ui.update { it.copy(auditLoading = true) }
            try {
                val events = repo.listAuditEvents(
                    repoId = repoId,
                    action = action,
                    decision = decision,
                    limit = 100,
                )
                _ui.update { it.copy(auditEvents = events, auditLoading = false) }
            } catch (e: Exception) {
                _ui.update { it.copy(auditLoading = false) }
                settingsFail("Could not load audit events", e)
            }
        }
    }

    fun exportAuditEvents(repoId: String? = null, action: String? = null) {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "audit:export", settingsError = null, settingsNotice = null) }
            try {
                val exported = repo.exportAuditEvents(repoId, action)
                val content = prettyJson.encodeToString(AuditExportResponse.serializer(), exported)
                val path = writeExportFile("orion-audit-${timestampSlug()}.json", content)
                _ui.update {
                    it.copy(
                        auditExport = exported,
                        settingsBusy = null,
                        settingsNotice = "Exported ${exported.count} audit event(s) to $path",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Audit export failed", e)
            }
        }
    }

    // --- Data exports & conversation cleanup ---
    fun refreshDataExports() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                _ui.update { it.copy(dataExports = repo.listDataExports()) }
            } catch (_: Exception) {
            }
        }
    }

    fun createAndDownloadExport(kind: String) {
        if (!requireAuth("export your data")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "export:$kind", settingsError = null, settingsNotice = null) }
            try {
                val job = repo.createDataExport(kind)
                val bundle = repo.downloadDataExport(job.id)
                val data = bundle.data ?: JsonObject(emptyMap())
                val content = prettyJson.encodeToString(JsonElement.serializer(), data)
                val path = writeExportFile("orion-${job.kind}-${job.id.take(8)}.json", content)
                _ui.update { state ->
                    state.copy(
                        dataExports = (listOf(job) + state.dataExports.filterNot { it.id == job.id }),
                        settingsBusy = null,
                        settingsNotice = "Exported sanitized ${kind.replace('_', ' ')} bundle to $path",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Export failed", e)
            }
        }
    }

    fun downloadExistingExport(exportId: String, kind: String) {
        if (!requireAuth("download an export")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "download:$exportId", settingsError = null, settingsNotice = null) }
            try {
                val bundle = repo.downloadDataExport(exportId)
                val data = bundle.data ?: JsonObject(emptyMap())
                val content = prettyJson.encodeToString(JsonElement.serializer(), data)
                val path = writeExportFile("orion-${kind}-${exportId.take(8)}.json", content)
                _ui.update {
                    it.copy(
                        settingsBusy = null,
                        settingsNotice = "Downloaded export to $path",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Download failed", e)
            }
        }
    }

    fun archiveConversations(sessionIds: List<String>) {
        if (sessionIds.isEmpty()) return
        if (!requireAuth("archive conversations")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "conversations:archive", settingsError = null, settingsNotice = null) }
            try {
                val res = repo.archiveConversations(sessionIds)
                settingsOk("Archived ${res.archivedCount} conversation(s).")
                refreshSessions()
            } catch (e: Exception) {
                settingsFail("Archive failed", e)
            }
        }
    }

    fun deleteConversations(sessionIds: List<String>) {
        if (sessionIds.isEmpty()) return
        if (!requireAuth("delete conversations")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "conversations:delete", settingsError = null, settingsNotice = null) }
            try {
                val res = repo.deleteConversations(sessionIds)
                val activeCleared = _ui.value.activeSessionId in sessionIds
                _ui.update { state ->
                    state.copy(
                        activeSessionId = if (activeCleared) null else state.activeSessionId,
                        messages = if (activeCleared) emptyList() else state.messages,
                    )
                }
                settingsOk("Deleted ${res.deletedCount} conversation(s).")
                refreshSessions()
            } catch (e: Exception) {
                settingsFail("Delete failed", e)
            }
        }
    }

    fun clearAllConversations(confirmation: String) {
        if (!requireAuth("clear conversation history")) return
        if (confirmation.trim() != "CLEAR HISTORY") {
            _ui.update {
                it.copy(
                    settingsError = "Type 'CLEAR HISTORY' exactly to confirm clearing all conversations.",
                    settingsNotice = null,
                )
            }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "conversations:clear_all", settingsError = null, settingsNotice = null) }
            try {
                val res = repo.deleteConversations(emptyList(), allSessions = true, confirmation = confirmation.trim())
                _ui.update { state ->
                    state.copy(activeSessionId = null, messages = emptyList(), sessions = emptyList())
                }
                settingsOk("Cleared ${res.deletedCount} conversation(s).")
                refreshSessions()
            } catch (e: Exception) {
                settingsFail("Clear history failed", e)
            }
        }
    }

    // --- Devices & local storage ---
    fun refreshDevices() {
        refreshStorageStats()
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                val list = repo.listDevices()
                _ui.update { it.copy(devices = list) }
            } catch (_: Exception) {
            }
        }
    }

    fun refreshStorageStats() {
        viewModelScope.launch {
            val stats = withContext(Dispatchers.IO) { computeStorageStats() }
            _ui.update { it.copy(storageStats = stats) }
        }
    }

    fun saveLocalDeviceSettings(
        deviceName: String? = null,
        storageLimitMb: Int? = null,
        autoCleanupSnapshots: Boolean? = null,
        autoCleanupDays: Int? = null,
        preferredRuntime: String? = null,
        localWorkspacePath: String? = null,
    ) {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "device_settings", settingsError = null, settingsNotice = null) }
            try {
                val current = _ui.value.localDevice
                val next = current.copy(
                    deviceId = current.deviceId,
                    deviceName = deviceName?.trim()?.takeIf { it.isNotBlank() } ?: current.deviceName,
                    storageLimitMb = storageLimitMb ?: current.storageLimitMb,
                    autoCleanupSnapshots = autoCleanupSnapshots ?: current.autoCleanupSnapshots,
                    autoCleanupDays = autoCleanupDays ?: current.autoCleanupDays,
                    preferredRuntime = preferredRuntime ?: current.preferredRuntime,
                    localWorkspacePath = localWorkspacePath ?: current.localWorkspacePath,
                )
                prefs.saveDeviceSettings(next)
                val saved = prefs.getDeviceSettings()
                _ui.update { it.copy(localDevice = saved) }
                if (_ui.value.isAuthenticated) {
                    try {
                        val registered = repo.upsertDevice(saved.deviceId, deviceRegistrationRequest(saved))
                        _ui.update { state ->
                            state.copy(
                                devices = listOf(registered) + state.devices.filterNot { it.deviceId == registered.deviceId },
                                settingsBusy = null,
                                settingsNotice = "Saved device storage policy and synced registration.",
                                settingsError = null,
                            )
                        }
                    } catch (e: Exception) {
                        settingsFail("Saved locally, but device sync failed", e)
                    }
                } else {
                    settingsOk("Saved on this device. Sign in to sync device registration.")
                }
            } catch (e: Exception) {
                settingsFail("Device settings failed", e)
            }
        }
    }

    fun registerCurrentDevice() {
        if (!requireAuth("sync device registration")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "device_register", settingsError = null, settingsNotice = null) }
            try {
                val current = _ui.value.localDevice
                val registered = repo.upsertDevice(current.deviceId, deviceRegistrationRequest(current))
                _ui.update { state ->
                    state.copy(
                        devices = listOf(registered) + state.devices.filterNot { it.deviceId == registered.deviceId },
                        settingsBusy = null,
                        settingsNotice = "Device registered (${registered.deviceName}).",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Device registration failed", e)
            }
        }
    }

    fun clearOrionCache() {
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "cache_clear", settingsError = null, settingsNotice = null) }
            try {
                val before = withContext(Dispatchers.IO) { computeStorageStats() }
                withContext(Dispatchers.IO) {
                    val dirs = listOfNotNull(
                        appContext.cacheDir,
                        appContext.codeCacheDir,
                        appContext.externalCacheDir,
                        File(appContext.filesDir, "snapshots"),
                    )
                    dirs.forEach { dir ->
                        if (dir.exists() && dir.isDirectory) {
                            dir.listFiles()?.forEach { child -> runCatching { child.deleteRecursively() } }
                        }
                    }
                }
                val after = withContext(Dispatchers.IO) { computeStorageStats() }
                val freed = maxOf(0L, before.tempBytes + before.snapshotsBytes - after.tempBytes - after.snapshotsBytes)
                _ui.update {
                    it.copy(
                        storageStats = after,
                        settingsBusy = null,
                        settingsNotice = "Cleared cache and ${before.snapshotCount} snapshot(s) (${formatBytes(freed)} freed). Credentials and settings preserved.",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Cache cleanup failed", e)
            }
        }
    }

    private fun deviceRegistrationRequest(settings: LocalDeviceSettings): DeviceRegistrationRequest {
        val prefsJson = buildJsonObject {
            put("storage_limit_mb", settings.storageLimitMb)
            put("auto_cleanup_snapshots", settings.autoCleanupSnapshots)
            put("auto_cleanup_days", settings.autoCleanupDays)
            put("preferred_runtime", settings.preferredRuntime)
        }
        return DeviceRegistrationRequest(
            deviceName = settings.deviceName.ifBlank { "Android device" },
            platform = "android",
            appVersion = BuildConfig.VERSION_NAME,
            preferences = prefsJson,
        )
    }

    // --- Usage ---
    fun refreshUsage() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            _ui.update { it.copy(usageLoading = true) }
            try {
                val summary = repo.usageSummary(_ui.value.activeWorkspaceId)
                _ui.update { it.copy(usageSummary = summary, usageLoading = false) }
            } catch (e: Exception) {
                _ui.update { it.copy(usageLoading = false) }
                settingsFail("Could not load usage summary", e)
            }
        }
    }

    // --- Security monitoring configuration ---
    fun refreshMonitoringOverview() {
        if (!_ui.value.isAuthenticated) return
        val repoId = _ui.value.selectedRepoId?.takeIf { it.isNotBlank() } ?: return
        viewModelScope.launch {
            try {
                val overview = repo.repoSecurityOverview(repoId)
                _ui.update { it.copy(monitoringOverview = overview) }
            } catch (_: Exception) {
            }
        }
    }

    fun enrollMonitoring(
        enabled: Boolean,
        autoRepair: Boolean,
        scanFrequency: String,
        monitoredBranches: List<String>,
        activeScanners: List<String>,
    ) {
        if (!requireAuth("update monitoring settings")) return
        val repoId = _ui.value.selectedRepoId
        if (repoId.isNullOrBlank()) {
            _ui.update {
                it.copy(
                    settingsError = "Select a repository first before configuring monitoring.",
                    settingsNotice = null,
                )
            }
            return
        }
        val branches = monitoredBranches.map { it.trim() }.filter { it.isNotBlank() }.distinct()
        if (branches.isEmpty()) {
            _ui.update { it.copy(settingsError = "Add at least one monitored branch.", settingsNotice = null) }
            return
        }
        if (activeScanners.isEmpty()) {
            _ui.update { it.copy(settingsError = "Select at least one scanner.", settingsNotice = null) }
            return
        }
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "monitoring", settingsError = null, settingsNotice = null) }
            try {
                val result = repo.enrollMonitoring(
                    repoId,
                    MonitoringEnrollmentRequest(
                        enabled = enabled,
                        autoRepair = autoRepair,
                        scanFrequency = scanFrequency,
                        monitoredBranches = branches,
                        activeScanners = activeScanners,
                    ),
                )
                val baseline = result.baselineJobs.size
                settingsOk(
                    if (enabled) {
                        "Monitoring enabled for branch(es): ${branches.joinToString(", ")}" +
                            if (baseline > 0) " · $baseline baseline scan job(s) queued." else "."
                    } else {
                        "Continuous monitoring disabled."
                    },
                )
                refreshMonitoringOverview()
                refreshSecurity()
                refreshRepos()
                refreshAuditEvents()
            } catch (e: Exception) {
                if (e.httpStatusCode() == 403) {
                    settingsFail("Maintainer role required to configure monitoring", e)
                } else {
                    settingsFail("Monitoring update failed", e)
                }
            }
        }
    }

    fun disableRepository(repoId: String) {
        if (!requireAuth("disable repository automation")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "repo_disable", settingsError = null, settingsNotice = null) }
            try {
                repo.disableRepository(repoId)
                settingsOk("Repository automation and monitoring emergency-disabled. Active tasks cancelled and pending approvals revoked.")
                refreshRepos()
                refreshMonitoringOverview()
                refreshSecurity()
            } catch (e: Exception) {
                if (e.httpStatusCode() == 403) {
                    settingsFail("Admin role required to disable repository automation", e)
                } else {
                    settingsFail("Emergency disable failed", e)
                }
            }
        }
    }

    // --- Memory settings ---
    fun refreshMemorySettings() {
        if (!_ui.value.isAuthenticated) return
        viewModelScope.launch {
            try {
                val settings = repo.memorySettings(_ui.value.activeWorkspaceId, _ui.value.selectedRepoId)
                _ui.update { it.copy(memorySettings = settings) }
            } catch (_: Exception) {
            }
        }
    }

    fun updateMemorySettings(
        scope: String,
        workspaceId: String?,
        repoId: String?,
        enabled: Boolean? = null,
        autoRetrieve: Boolean? = null,
        autoSave: Boolean? = null,
        approvalPolicy: String? = null,
        retentionDays: Int? = null,
    ) {
        if (!requireAuth("update memory settings")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "memory_settings:$scope", settingsError = null, settingsNotice = null) }
            try {
                val updated: MemoryScopeConfig = repo.updateMemorySettings(
                    MemoryScopePatchRequest(
                        scope = scope,
                        workspaceId = workspaceId,
                        repoId = repoId,
                        enabled = enabled,
                        autoRetrieve = autoRetrieve,
                        autoSave = autoSave,
                        approvalPolicy = approvalPolicy,
                        retentionDays = retentionDays,
                    ),
                )
                _ui.update { state ->
                    val current = state.memorySettings
                    val newScopes = (current?.scopes ?: emptyMap()) + (scope to updated)
                    state.copy(
                        memorySettings = current?.copy(scopes = newScopes),
                        settingsBusy = null,
                        settingsNotice = "Saved memory settings for $scope scope.",
                        settingsError = null,
                    )
                }
                refreshMemorySettings()
                refreshMemory()
            } catch (e: Exception) {
                if (e.httpStatusCode() == 403) {
                    settingsFail("Admin role required to update workspace or repository memory settings", e)
                } else {
                    settingsFail("Memory settings update failed", e)
                }
            }
        }
    }

    fun exportMemoryScope(scope: String) {
        if (!requireAuth("export memory data")) return
        viewModelScope.launch {
            _ui.update { it.copy(settingsBusy = "memory_export:$scope", settingsError = null, settingsNotice = null) }
            try {
                val exported = repo.exportMemory(
                    MemoryExportRequest(
                        scope = scope,
                        workspaceId = _ui.value.activeWorkspaceId,
                        repoId = _ui.value.selectedRepoId,
                    ),
                )
                val content = prettyJson.encodeToString(MemoryExportResponse.serializer(), exported)
                val path = writeExportFile("orion-memory-${scope}-${timestampSlug()}.json", content)
                _ui.update {
                    it.copy(
                        settingsBusy = null,
                        settingsNotice = "Exported $scope memory to $path",
                        settingsError = null,
                    )
                }
            } catch (e: Exception) {
                settingsFail("Memory export failed", e)
            }
        }
    }

    private fun timestampSlug(): String =
        SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date())

    private suspend fun writeExportFile(fileName: String, content: String): String = withContext(Dispatchers.IO) {
        val dir = appContext.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
            ?: File(appContext.filesDir, "exports")
        dir.mkdirs()
        val file = File(dir, fileName)
        file.writeText(content)
        file.absolutePath
    }

    private fun computeStorageStats(): DeviceStorageStats {
        val snapshotsDir = File(appContext.filesDir, "snapshots")
        val snapshotCount = snapshotsDir.listFiles()?.count { it.isDirectory } ?: 0
        val snapshotBytes = dirSize(snapshotsDir)
        val tempDirs = listOfNotNull(
            appContext.cacheDir,
            appContext.codeCacheDir,
            appContext.externalCacheDir,
        ).distinctBy { it.absolutePath }
        val tempBytes = tempDirs.sumOf { dirSize(it) }
        return DeviceStorageStats(
            snapshotsDir = snapshotsDir.absolutePath,
            snapshotsBytes = snapshotBytes,
            snapshotCount = snapshotCount,
            configDir = appContext.filesDir.absolutePath,
            tempBytes = tempBytes,
        )
    }

    private fun dirSize(file: File?): Long {
        if (file == null || !file.exists()) return 0L
        return if (file.isFile) {
            file.length()
        } else {
            file.listFiles()?.sumOf { dirSize(it) } ?: 0L
        }
    }

    private fun formatBytes(bytes: Long): String {
        return when {
            bytes <= 0L -> "0 B"
            bytes < 1024L -> "$bytes B"
            bytes < 1024L * 1024L -> String.format(Locale.US, "%.1f KB", bytes / 1024.0)
            else -> String.format(Locale.US, "%.2f MB", bytes / (1024.0 * 1024.0))
        }
    }

    private fun normalizeSupabaseUrl(raw: String): String {
        val trimmed = raw.trim().trimEnd('/')
        if (trimmed.isBlank()) return ""
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) trimmed else "https://$trimmed"
    }
}
