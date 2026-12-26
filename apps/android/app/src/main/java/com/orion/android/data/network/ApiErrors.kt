package com.orion.android.data.network

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import retrofit2.HttpException
import java.io.IOException
import java.net.SocketTimeoutException

private val errorJson = Json { ignoreUnknownKeys = true; isLenient = true }

/** Converts network/API failures into actionable, human-readable messages. */
fun Throwable.friendlyMessage(): String {
    val details = message.orEmpty()
    return when (this) {
        is SocketTimeoutException -> "Request timed out. Check your connection and try again."
        is HttpException -> {
            val code = code()
            val body = runCatching { response()?.errorBody()?.string() }.getOrNull()
            val detail = parseDetail(body)
            when {
                !detail.isNullOrBlank() -> detail
                code == 429 -> "Server is rate-limiting requests (HTTP 429). Wait a moment and try again."
                code == 401 -> "Session expired or unauthorized. Sign in again."
                code == 403 -> "You do not have permission for this action (HTTP 403)."
                code == 404 -> "Not found (HTTP 404)."
                code == 422 -> "Some fields are invalid (HTTP 422)."
                code in 500..599 -> "Server is temporarily unavailable (HTTP $code). Try again shortly."
                else -> "Request failed (HTTP $code)."
            }
        }
        is IOException -> "Network error: ${details.ifBlank { "could not reach the server" }}"
        else -> details.ifBlank { "Something went wrong." }
    }
}

fun Throwable.httpStatusCode(): Int? = (this as? HttpException)?.code()

private fun parseDetail(body: String?): String? {
    if (body.isNullOrBlank()) return null
    return runCatching {
        val root = errorJson.parseToJsonElement(body)
        val detail: JsonElement? = (root as? JsonObject)?.get("detail")
            ?: (root as? JsonObject)?.get("message")
        when (detail) {
            is JsonPrimitive -> detail.content.takeIf { it.isNotBlank() && it != "null" }
            is JsonArray -> detail.mapNotNull { item ->
                when (item) {
                    is JsonPrimitive -> item.content
                    is JsonObject -> {
                        val msg = (item["msg"] as? JsonPrimitive)?.content
                        val loc = (item["loc"] as? JsonArray)
                            ?.mapNotNull { (it as? JsonPrimitive)?.content }
                            ?.joinToString(".")
                        if (msg != null) listOfNotNull(loc, msg).joinToString(": ") else null
                    }
                    else -> null
                }
            }.joinToString("; ").takeIf { it.isNotBlank() }
            is JsonObject -> (detail["message"] as? JsonPrimitive)?.content
                ?: (detail["code"] as? JsonPrimitive)?.content
            else -> null
        }
    }.getOrNull()
}
