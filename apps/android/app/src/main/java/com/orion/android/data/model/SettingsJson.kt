package com.orion.android.data.model

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonObjectBuilder
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.put

/** Safe accessors for dynamic settings preference JSON returned by the backend. */

fun JsonObject?.objOrEmpty(key: String): JsonObject {
    val value = this?.get(key)
    return (value as? JsonObject) ?: JsonObject(emptyMap())
}

fun JsonObject?.strOr(key: String, default: String = ""): String {
    val value = this?.get(key) as? JsonPrimitive ?: return default
    if (value.isString) return value.content
    return value.content.ifBlank { default }
}

fun JsonObject?.nullableStr(key: String): String? {
    val value = this?.get(key) as? JsonPrimitive ?: return null
    if (value.content == "null") return null
    val content = value.content
    return content.ifBlank { null }
}

fun JsonObject?.boolOr(key: String, default: Boolean = false): Boolean {
    val value = this?.get(key) as? JsonPrimitive ?: return default
    return value.booleanOrNull ?: default
}

fun JsonObject?.intOr(key: String, default: Int = 0): Int {
    val value = this?.get(key) as? JsonPrimitive ?: return default
    return value.intOrNull ?: value.doubleOrNull?.toInt() ?: default
}

fun JsonObject?.doubleOr(key: String, default: Double = 0.0): Double {
    val value = this?.get(key) as? JsonPrimitive ?: return default
    return value.doubleOrNull ?: value.intOrNull?.toDouble() ?: default
}

fun JsonObject?.strListOr(key: String, default: List<String> = emptyList()): List<String> {
    val value = this?.get(key) as? JsonArray ?: return default
    return value.mapNotNull { (it as? JsonPrimitive)?.content }
}

fun JsonObject?.stringMapOrEmpty(key: String): Map<String, String> {
    val obj = objOrEmpty(key)
    return obj.mapNotNull { (k, v) ->
        val primitive = v as? JsonPrimitive ?: return@mapNotNull null
        k to primitive.content
    }.toMap()
}

fun jsonObjectOf(vararg pairs: Pair<String, JsonElement>): JsonObject =
    JsonObject(linkedMapOf(*pairs))

fun jsonString(value: String): JsonElement = JsonPrimitive(value)

fun jsonNullableString(value: String?): JsonElement =
    if (value == null) JsonNull else JsonPrimitive(value)

fun jsonBool(value: Boolean): JsonElement = JsonPrimitive(value)

fun jsonInt(value: Int): JsonElement = JsonPrimitive(value)

fun jsonDouble(value: Double): JsonElement = JsonPrimitive(value)

fun jsonStringList(values: List<String>): JsonArray =
    buildJsonArray { values.forEach { add(JsonPrimitive(it)) } }

fun jsonStringMap(values: Map<String, String>): JsonObject =
    buildJsonObject { values.forEach { (k, v) -> put(k, v) } }

fun jsonMutablePatch(builder: JsonObjectBuilder.() -> Unit): JsonObject = buildJsonObject(builder)

fun JsonObject.mergeWith(patch: JsonObject): JsonObject {
    val merged = linkedMapOf<String, JsonElement>()
    merged.putAll(this)
    for ((key, value) in patch) {
        val existing = merged[key]
        if (existing is JsonObject && value is JsonObject) {
            merged[key] = existing.mergeWith(value)
        } else {
            merged[key] = value
        }
    }
    return JsonObject(merged)
}

/** Convert a JSON primitive/object into a compact display string for audit metadata. */
fun JsonElement?.displayJson(): String {
    if (this == null) return ""
    return toString()
}

fun JsonObject.toMutableDeepMap(): Map<String, Any?> = entries.associate { (k, v) ->
    k to when (v) {
        is JsonObject -> v.toMutableDeepMap()
        is JsonArray -> v.map { item ->
            when (item) {
                is JsonObject -> item.toMutableDeepMap()
                is JsonPrimitive -> item.content
                else -> item.toString()
            }
        }
        is JsonPrimitive -> if (v.booleanOrNull != null) v.booleanOrNull else v.content
        else -> v.toString()
    }
}
