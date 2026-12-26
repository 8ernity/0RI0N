package com.orion.android.data.storage

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.util.UUID

private val Context.orionDataStore: DataStore<Preferences> by preferencesDataStore(name = "orion_prefs")

data class PendingPairing(
    val pairingId: String,
    val clientNonce: String,
    val clientSecret: String,
)

data class LocalDeviceSettings(
    val deviceId: String = "",
    val deviceName: String = "Android device",
    val storageLimitMb: Int = 512,
    val autoCleanupSnapshots: Boolean = true,
    val autoCleanupDays: Int = 30,
    val preferredRuntime: String = "docker",
    val localWorkspacePath: String = "",
)

data class DeviceStorageStats(
    val snapshotsDir: String = "",
    val snapshotsBytes: Long = 0L,
    val snapshotCount: Int = 0,
    val configDir: String = "",
    val tempBytes: Long = 0L,
)

class OrionPreferences(private val context: Context) {

    companion object {
        const val DEFAULT_BASE_URL = "https://orion-8ernity.onrender.com"
        const val STAGING_BASE_URL = "https://orion-api-staging-8fd9.onrender.com"

        private val KEY_BASE_URL = stringPreferencesKey("base_url")
        private val KEY_PAIRING_ID = stringPreferencesKey("pairing_id")
        private val KEY_PAIRING_NONCE = stringPreferencesKey("pairing_nonce")
        private val KEY_PAIRING_SECRET = stringPreferencesKey("pairing_client_secret")
        private val KEY_ACCESS_TOKEN = stringPreferencesKey("access_token")
        private val KEY_USER_EMAIL = stringPreferencesKey("user_email")
        private val KEY_USER_NAME = stringPreferencesKey("user_name")
        private val KEY_SELECTED_REPO_ID = stringPreferencesKey("selected_repo_id")
        private val KEY_SELECTED_REPO_NAME = stringPreferencesKey("selected_repo_name")
        private val KEY_SELECTED_MODEL = stringPreferencesKey("selected_model")
        private val KEY_BANNER_DISMISSED = booleanPreferencesKey("banner_dismissed")
        private val KEY_DAILY_ALERTS_ENABLED = booleanPreferencesKey("daily_alerts_enabled")
        private val KEY_LAST_NOTIF_ID = stringPreferencesKey("last_notif_id")
        private val KEY_SUPABASE_URL = stringPreferencesKey("supabase_url")
        private val KEY_SUPABASE_ANON_KEY = stringPreferencesKey("supabase_anon_key")
        private val KEY_SUPABASE_REFRESH_TOKEN = stringPreferencesKey("supabase_refresh_token")
        private val KEY_SUPABASE_MANUAL = booleanPreferencesKey("supabase_manual_config")
        private val KEY_SUPABASE_CODE_VERIFIER = stringPreferencesKey("supabase_code_verifier")
        private val KEY_GUEST_MODE = booleanPreferencesKey("guest_mode")
        private val KEY_DEVICE_ID = stringPreferencesKey("device_id")
        private val KEY_DEVICE_NAME = stringPreferencesKey("device_name")
        private val KEY_STORAGE_LIMIT_MB = intPreferencesKey("storage_limit_mb")
        private val KEY_AUTO_CLEANUP_SNAPSHOTS = booleanPreferencesKey("auto_cleanup_snapshots")
        private val KEY_AUTO_CLEANUP_DAYS = intPreferencesKey("auto_cleanup_days")
        private val KEY_PREFERRED_RUNTIME = stringPreferencesKey("preferred_runtime")
        private val KEY_LOCAL_WORKSPACE_PATH = stringPreferencesKey("local_workspace_path")
        private val KEY_APPEARANCE_JSON = stringPreferencesKey("appearance_json")
        private val KEY_LOCAL_AVATAR_PATH = stringPreferencesKey("local_avatar_path")
    }

    val baseUrlFlow: Flow<String> = context.orionDataStore.data.map {
        normalizeUrl(it[KEY_BASE_URL] ?: DEFAULT_BASE_URL)
    }

    val accessTokenFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_ACCESS_TOKEN].orEmpty()
    }

    val userEmailFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_USER_EMAIL].orEmpty()
    }

    val userNameFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_USER_NAME].orEmpty()
    }

    val selectedRepoIdFlow: Flow<String?> = context.orionDataStore.data.map {
        it[KEY_SELECTED_REPO_ID]
    }

    val selectedRepoNameFlow: Flow<String?> = context.orionDataStore.data.map {
        it[KEY_SELECTED_REPO_NAME]
    }

    val selectedModelFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_SELECTED_MODEL].orEmpty()
    }

    val bannerDismissedFlow: Flow<Boolean> = context.orionDataStore.data.map {
        it[KEY_BANNER_DISMISSED] ?: false
    }

    val dailyAlertsEnabledFlow: Flow<Boolean> = context.orionDataStore.data.map {
        it[KEY_DAILY_ALERTS_ENABLED] ?: true
    }

    val supabaseUrlFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_SUPABASE_URL].orEmpty()
    }

    val supabaseAnonKeyFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_SUPABASE_ANON_KEY].orEmpty()
    }

    val supabaseManualFlow: Flow<Boolean> = context.orionDataStore.data.map {
        it[KEY_SUPABASE_MANUAL] ?: false
    }

    val guestModeFlow: Flow<Boolean> = context.orionDataStore.data.map {
        it[KEY_GUEST_MODE] ?: false
    }

    val appearanceJsonFlow: Flow<String> = context.orionDataStore.data.map {
        it[KEY_APPEARANCE_JSON].orEmpty()
    }

    suspend fun getAppearanceJson(): String = appearanceJsonFlow.first()

    suspend fun setAppearanceJson(json: String) {
        context.orionDataStore.edit { it[KEY_APPEARANCE_JSON] = json }
    }

    suspend fun getLocalAvatarPath(): String? =
        context.orionDataStore.data.first()[KEY_LOCAL_AVATAR_PATH]?.takeIf { it.isNotBlank() }

    suspend fun setLocalAvatarPath(path: String?) {
        context.orionDataStore.edit {
            if (path.isNullOrBlank()) {
                it.remove(KEY_LOCAL_AVATAR_PATH)
            } else {
                it[KEY_LOCAL_AVATAR_PATH] = path
            }
        }
    }

    suspend fun getDeviceSettings(): LocalDeviceSettings {
        val current = context.orionDataStore.data.first()
        var id = current[KEY_DEVICE_ID].orEmpty()
        if (id.isBlank()) {
            id = "android-${UUID.randomUUID().toString().take(18)}"
            context.orionDataStore.edit { it[KEY_DEVICE_ID] = id }
        }
        return LocalDeviceSettings(
            deviceId = id,
            deviceName = current[KEY_DEVICE_NAME]?.takeIf { it.isNotBlank() } ?: "Android device",
            storageLimitMb = current[KEY_STORAGE_LIMIT_MB] ?: 512,
            autoCleanupSnapshots = current[KEY_AUTO_CLEANUP_SNAPSHOTS] ?: true,
            autoCleanupDays = current[KEY_AUTO_CLEANUP_DAYS] ?: 30,
            preferredRuntime = current[KEY_PREFERRED_RUNTIME]?.takeIf { it.isNotBlank() } ?: "docker",
            localWorkspacePath = current[KEY_LOCAL_WORKSPACE_PATH].orEmpty(),
        )
    }

    suspend fun saveDeviceSettings(settings: LocalDeviceSettings) {
        val existing = getDeviceSettings()
        val id = settings.deviceId.ifBlank { existing.deviceId }
        context.orionDataStore.edit {
            it[KEY_DEVICE_ID] = id
            it[KEY_DEVICE_NAME] = settings.deviceName.trim().ifBlank { "Android device" }
            it[KEY_STORAGE_LIMIT_MB] = settings.storageLimitMb.coerceIn(64, 51200)
            it[KEY_AUTO_CLEANUP_SNAPSHOTS] = settings.autoCleanupSnapshots
            it[KEY_AUTO_CLEANUP_DAYS] = settings.autoCleanupDays.coerceIn(1, 365)
            it[KEY_PREFERRED_RUNTIME] = settings.preferredRuntime.ifBlank { "docker" }
            it[KEY_LOCAL_WORKSPACE_PATH] = settings.localWorkspacePath.trim()
        }
    }

    val localDeviceSettingsFlow: Flow<LocalDeviceSettings> = context.orionDataStore.data.map { prefs ->
        LocalDeviceSettings(
            deviceId = prefs[KEY_DEVICE_ID].orEmpty(),
            deviceName = prefs[KEY_DEVICE_NAME]?.takeIf { it.isNotBlank() } ?: "Android device",
            storageLimitMb = prefs[KEY_STORAGE_LIMIT_MB] ?: 512,
            autoCleanupSnapshots = prefs[KEY_AUTO_CLEANUP_SNAPSHOTS] ?: true,
            autoCleanupDays = prefs[KEY_AUTO_CLEANUP_DAYS] ?: 30,
            preferredRuntime = prefs[KEY_PREFERRED_RUNTIME]?.takeIf { it.isNotBlank() } ?: "docker",
            localWorkspacePath = prefs[KEY_LOCAL_WORKSPACE_PATH].orEmpty(),
        )
    }

    suspend fun getBaseUrl(): String = baseUrlFlow.first()
    suspend fun getAccessToken(): String = accessTokenFlow.first()
    suspend fun getLastNotifId(): String? = context.orionDataStore.data.first()[KEY_LAST_NOTIF_ID]
    suspend fun getSupabaseUrl(): String = supabaseUrlFlow.first()
    suspend fun getSupabaseAnonKey(): String = supabaseAnonKeyFlow.first()
    suspend fun isSupabaseManual(): Boolean = supabaseManualFlow.first()
    suspend fun getSupabaseRefreshToken(): String = accessTokenOrEmpty(KEY_SUPABASE_REFRESH_TOKEN)

    private suspend fun accessTokenOrEmpty(key: Preferences.Key<String>): String =
        context.orionDataStore.data.first()[key].orEmpty()

    suspend fun setSupabaseConfig(url: String, anonKey: String, manual: Boolean = false) {
        context.orionDataStore.edit {
            it[KEY_SUPABASE_URL] = url.trim().trimEnd('/')
            it[KEY_SUPABASE_ANON_KEY] = anonKey.trim()
            it[KEY_SUPABASE_MANUAL] = manual
        }
    }

    suspend fun setSupabaseRefreshToken(token: String?) {
        context.orionDataStore.edit {
            if (token.isNullOrBlank()) {
                it.remove(KEY_SUPABASE_REFRESH_TOKEN)
            } else {
                it[KEY_SUPABASE_REFRESH_TOKEN] = token.trim()
            }
        }
    }

    suspend fun setGuestMode(guest: Boolean) {
        context.orionDataStore.edit { it[KEY_GUEST_MODE] = guest }
    }

    suspend fun setSupabaseCodeVerifier(verifier: String?) {
        context.orionDataStore.edit {
            if (verifier.isNullOrBlank()) {
                it.remove(KEY_SUPABASE_CODE_VERIFIER)
            } else {
                it[KEY_SUPABASE_CODE_VERIFIER] = verifier
            }
        }
    }

    suspend fun getSupabaseCodeVerifier(): String? =
        context.orionDataStore.data.first()[KEY_SUPABASE_CODE_VERIFIER]?.takeIf { it.isNotBlank() }

    suspend fun clearSupabaseManualConfig() {
        context.orionDataStore.edit {
            it.remove(KEY_SUPABASE_URL)
            it.remove(KEY_SUPABASE_ANON_KEY)
            it.remove(KEY_SUPABASE_MANUAL)
        }
    }

    suspend fun setBaseUrl(url: String) {
        context.orionDataStore.edit { it[KEY_BASE_URL] = normalizeUrl(url) }
    }

    suspend fun setAuth(token: String, email: String, name: String?) {
        context.orionDataStore.edit {
            it[KEY_ACCESS_TOKEN] = token.trim()
            it[KEY_USER_EMAIL] = email.trim()
            it[KEY_USER_NAME] = name.orEmpty().trim()
        }
    }

    suspend fun setPendingPairing(pairingId: String, clientNonce: String, clientSecret: String) {
        context.orionDataStore.edit {
            it[KEY_PAIRING_ID] = pairingId.trim()
            it[KEY_PAIRING_NONCE] = clientNonce.trim()
            it[KEY_PAIRING_SECRET] = clientSecret.trim()
        }
    }

    suspend fun getPendingPairing(): PendingPairing? {
        val prefs = context.orionDataStore.data.first()
        val pairingId = prefs[KEY_PAIRING_ID].orEmpty()
        val nonce = prefs[KEY_PAIRING_NONCE].orEmpty()
        val secret = prefs[KEY_PAIRING_SECRET].orEmpty()
        if (pairingId.isBlank() || nonce.isBlank() || secret.isBlank()) return null
        return PendingPairing(pairingId = pairingId, clientNonce = nonce, clientSecret = secret)
    }

    suspend fun clearPendingPairing() {
        context.orionDataStore.edit {
            it.remove(KEY_PAIRING_ID)
            it.remove(KEY_PAIRING_NONCE)
            it.remove(KEY_PAIRING_SECRET)
        }
    }

    suspend fun clearAuth() {
        context.orionDataStore.edit {
            it.remove(KEY_ACCESS_TOKEN)
            it.remove(KEY_USER_EMAIL)
            it.remove(KEY_USER_NAME)
            it.remove(KEY_SUPABASE_REFRESH_TOKEN)
            it.remove(KEY_SUPABASE_CODE_VERIFIER)
            it.remove(KEY_PAIRING_ID)
            it.remove(KEY_PAIRING_NONCE)
            it.remove(KEY_PAIRING_SECRET)
            it.remove(KEY_LOCAL_AVATAR_PATH)
        }
    }

    suspend fun setSelectedRepo(repoId: String?, repoName: String?) {
        context.orionDataStore.edit {
            if (repoId.isNullOrBlank()) {
                it.remove(KEY_SELECTED_REPO_ID)
                it.remove(KEY_SELECTED_REPO_NAME)
            } else {
                it[KEY_SELECTED_REPO_ID] = repoId
                it[KEY_SELECTED_REPO_NAME] = repoName.orEmpty()
            }
        }
    }

    suspend fun setSelectedModel(model: String) {
        context.orionDataStore.edit {
            if (model.isBlank()) {
                it.remove(KEY_SELECTED_MODEL)
            } else {
                it[KEY_SELECTED_MODEL] = model.trim()
            }
        }
    }

    suspend fun setBannerDismissed(dismissed: Boolean) {
        context.orionDataStore.edit { it[KEY_BANNER_DISMISSED] = dismissed }
    }

    suspend fun setDailyAlertsEnabled(enabled: Boolean) {
        context.orionDataStore.edit { it[KEY_DAILY_ALERTS_ENABLED] = enabled }
    }

    suspend fun setLastNotifId(id: String) {
        context.orionDataStore.edit { it[KEY_LAST_NOTIF_ID] = id }
    }

    private fun normalizeUrl(raw: String): String {
        val trimmed = raw.trim().ifBlank { DEFAULT_BASE_URL }.trimEnd('/')
        return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            "$trimmed/"
        } else {
            "https://$trimmed/"
        }
    }
}
