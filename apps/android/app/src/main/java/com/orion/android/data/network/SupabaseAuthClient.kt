package com.orion.android.data.network

import android.net.Uri
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.jsonObject
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.concurrent.TimeUnit

@Serializable
data class SupabaseAuthResult(
    @SerialName("access_token") val accessToken: String? = null,
    @SerialName("refresh_token") val refreshToken: String? = null,
    @SerialName("token_type") val tokenType: String? = null,
    val message: String? = null,
    val error: String? = null,
)

object SupabaseAuthClient {
    const val REDIRECT_URI = "orion://auth/callback"

    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
    }

    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(20, TimeUnit.SECONDS)
        .build()

    fun buildGoogleOAuthUrl(
        supabaseUrl: String,
        redirectTo: String = REDIRECT_URI,
        codeChallenge: String? = null,
    ): String = buildOAuthUrl(supabaseUrl, "google", redirectTo, codeChallenge)

    fun buildOAuthUrl(
        supabaseUrl: String,
        provider: String,
        redirectTo: String = REDIRECT_URI,
        codeChallenge: String? = null,
    ): String {
        val base = supabaseUrl.trim().trimEnd('/')
        val encodedProvider = URLEncoder.encode(provider.trim(), "UTF-8")
        val encodedRedirect = URLEncoder.encode(redirectTo, "UTF-8")
        val pkce = if (!codeChallenge.isNullOrBlank()) {
            "&code_challenge=${URLEncoder.encode(codeChallenge, "UTF-8")}&code_challenge_method=s256"
        } else {
            ""
        }
        return "$base/auth/v1/authorize?provider=$encodedProvider&redirect_to=$encodedRedirect$pkce"
    }

    /** Generates an RFC 7636 PKCE code verifier (43+ URL-safe characters). */
    fun generateCodeVerifier(): String {
        val bytes = ByteArray(32)
        SecureRandom().nextBytes(bytes)
        return Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
    }

    /** Derives the S256 code challenge for the verifier. */
    fun codeChallenge(verifier: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII))
        return Base64.encodeToString(digest, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING)
    }

    fun extractAccessToken(uri: Uri?): String? = extractParam(uri, "access_token")

    fun extractRefreshToken(uri: Uri?): String? = extractParam(uri, "refresh_token")

    fun extractCode(uri: Uri?): String? = extractParam(uri, "code")

    fun extractState(uri: Uri?): String? = extractParam(uri, "state")

    /** Generates a 64-character hex nonce for desktop-style pairing proof-of-possession. */
    fun generatePairingNonce(): String {
        val bytes = ByteArray(32)
        SecureRandom().nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    fun sha256Hex(value: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }

    private fun extractParam(uri: Uri?, name: String): String? {
        if (uri == null) return null
        uri.getQueryParameter(name)?.takeIf { it.isNotBlank() }?.let { return it }
        val fragment = uri.fragment ?: return null
        return fragment.split("&")
            .mapNotNull { part ->
                val idx = part.indexOf('=')
                if (idx <= 0) null else part.substring(0, idx) to Uri.decode(part.substring(idx + 1))
            }
            .firstOrNull { it.first == name }
            ?.second
            ?.takeIf { it.isNotBlank() }
    }

    fun extractAuthError(uri: Uri?): String? {
        if (uri == null) return null
        uri.getQueryParameter("error_description")?.takeIf { it.isNotBlank() }?.let { return it }
        uri.getQueryParameter("error")?.takeIf { it.isNotBlank() }?.let { return it }
        val fragment = uri.fragment ?: return null
        return fragment.split("&")
            .mapNotNull { part ->
                val idx = part.indexOf('=')
                if (idx <= 0) null else part.substring(0, idx) to Uri.decode(part.substring(idx + 1))
            }
            .firstOrNull { it.first == "error_description" || it.first == "error" }
            ?.second
            ?.replace("+", " ")
            ?.takeIf { it.isNotBlank() }
    }

    suspend fun signInWithPassword(
        supabaseUrl: String,
        anonKey: String,
        email: String,
        password: String,
    ): SupabaseAuthResult = withContext(Dispatchers.IO) {
        val base = supabaseUrl.trim().trimEnd('/')
        val payload = """{"email":${jsonQuote(email.trim())},"password":${jsonQuote(password)}}"""
        executeAuthPost("$base/auth/v1/token?grant_type=password", anonKey.trim(), payload)
    }

    suspend fun exchangeCodeForSession(
        supabaseUrl: String,
        anonKey: String,
        authCode: String,
        codeVerifier: String,
    ): SupabaseAuthResult = withContext(Dispatchers.IO) {
        val base = supabaseUrl.trim().trimEnd('/')
        val payload =
            """{"auth_code":${jsonQuote(authCode.trim())},"code_verifier":${jsonQuote(codeVerifier.trim())}}"""
        executeAuthPost("$base/auth/v1/token?grant_type=pkce", anonKey.trim(), payload)
    }

    suspend fun refreshSession(
        supabaseUrl: String,
        anonKey: String,
        refreshToken: String,
    ): SupabaseAuthResult = withContext(Dispatchers.IO) {
        val base = supabaseUrl.trim().trimEnd('/')
        val payload = """{"refresh_token":${jsonQuote(refreshToken.trim())}}"""
        executeAuthPost("$base/auth/v1/token?grant_type=refresh_token", anonKey.trim(), payload)
    }

    suspend fun signUpWithEmail(
        supabaseUrl: String,
        anonKey: String,
        email: String,
        password: String,
    ): SupabaseAuthResult = withContext(Dispatchers.IO) {
        val base = supabaseUrl.trim().trimEnd('/')
        val payload = """{"email":${jsonQuote(email.trim())},"password":${jsonQuote(password)}}"""
        executeAuthPost("$base/auth/v1/signup", anonKey.trim(), payload)
    }

    suspend fun sendMagicLink(
        supabaseUrl: String,
        anonKey: String,
        email: String,
        redirectTo: String = REDIRECT_URI,
    ): SupabaseAuthResult = withContext(Dispatchers.IO) {
        val base = supabaseUrl.trim().trimEnd('/')
        val encodedRedirect = URLEncoder.encode(redirectTo, "UTF-8")
        val payload =
            """{"email":${jsonQuote(email.trim())},"create_user":true,"data":{},"gotrue_meta_security":{}}"""
        val req = Request.Builder()
            .url("$base/auth/v1/otp?redirect_to=$encodedRedirect")
            .addHeader("apikey", anonKey.trim())
            .addHeader("Authorization", "Bearer ${anonKey.trim()}")
            .addHeader("Content-Type", "application/json")
            .post(payload.toRequestBody("application/json".toMediaType()))
            .build()
        http.newCall(req).execute().use { resp ->
            val raw = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                return@use SupabaseAuthResult(error = parseErrorMessage(raw, resp.code))
            }
            SupabaseAuthResult(message = "Check your email for a sign-in link, then open it on this phone.")
        }
    }

    private fun executeAuthPost(url: String, anonKey: String, jsonBody: String): SupabaseAuthResult {
        val req = Request.Builder()
            .url(url)
            .addHeader("apikey", anonKey)
            .addHeader("Authorization", "Bearer $anonKey")
            .addHeader("Content-Type", "application/json")
            .post(jsonBody.toRequestBody("application/json".toMediaType()))
            .build()

        return try {
            http.newCall(req).execute().use { resp ->
                val raw = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    return SupabaseAuthResult(error = parseErrorMessage(raw, resp.code))
                }
                val parsed = runCatching {
                    json.decodeFromString(SupabaseAuthResult.serializer(), raw)
                }.getOrElse {
                    return SupabaseAuthResult(error = "Unexpected Supabase response")
                }
                if (parsed.accessToken.isNullOrBlank()) {
                    parsed.copy(
                        message = parsed.message
                            ?: "Check your email to confirm your account, then sign in.",
                    )
                } else {
                    parsed
                }
            }
        } catch (e: Exception) {
            SupabaseAuthResult(
                error = "Could not reach Supabase (${e.message ?: "network error"}). Check your connection and try again.",
            )
        }
    }

    private fun parseErrorMessage(raw: String, code: Int): String {
        val parsed = runCatching {
            val obj = json.parseToJsonElement(raw).jsonObject
            val direct = obj.stringOrNull("error_description")
                ?: obj.stringOrNull("msg")
                ?: obj.stringOrNull("message")
                ?: obj.stringOrNull("error")
            val nested = (obj["error"] as? JsonObject)?.let { err ->
                err.stringOrNull("message") ?: err.stringOrNull("description") ?: err.stringOrNull("msg")
            }
            direct ?: nested ?: obj.stringOrNull("error_code")?.let { codeValue ->
                obj.stringOrNull("msg") ?: codeValue.replace('_', ' ')
            }
        }.getOrNull()
        if (!parsed.isNullOrBlank()) return parsed
        return when (code) {
            429 -> "Supabase is rate-limiting sign-in requests (HTTP 429). Wait a minute and try again."
            401, 403 -> "Sign-in was rejected. Check your email and password."
            in 500..599 -> "Supabase sign-in service is temporarily unavailable (HTTP $code). Try again shortly."
            else -> "Supabase auth error (HTTP $code)"
        }
    }

    private fun JsonObject.stringOrNull(key: String): String? {
        val element = this[key] as? JsonPrimitive ?: return null
        return element.content.takeIf { it.isNotBlank() && it != "null" }
    }

    private fun jsonQuote(value: String): String {
        val escaped = value
            .replace("\\", "\\\\")
            .replace("\"", "\\\"")
            .replace("\n", "\\n")
            .replace("\r", "\\r")
        return "\"$escaped\""
    }
}
