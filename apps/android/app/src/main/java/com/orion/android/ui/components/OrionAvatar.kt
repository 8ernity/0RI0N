package com.orion.android.ui.components

import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.ui.theme.OrionColors
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.util.concurrent.TimeUnit

private val avatarHttpClient: OkHttpClient by lazy {
    OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()
}

private val avatarCache = object : LruCache<String, ImageBitmap>(32) {
    override fun sizeOf(key: String, value: ImageBitmap): Int = 1
}

private fun validAvatarUrl(raw: String?): String? {
    val url = raw?.trim().orEmpty()
    if (url.isEmpty()) return null
    if (url.startsWith("https://") || url.startsWith("http://")) {
        return url.takeIf { it.length <= 2048 }
    }
    if (url.startsWith("file://")) return url
    if (url.startsWith("/")) return url
    if (url.startsWith("data:image/")) return url.takeIf { it.length <= 400_000 }
    return null
}

private fun decodeAvatar(bytes: ByteArray): ImageBitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sampleSize = 1
    while (bounds.outWidth / sampleSize > 512 || bounds.outHeight / sampleSize > 512) {
        sampleSize *= 2
    }
    val options = BitmapFactory.Options().apply { inSampleSize = sampleSize }
    val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options) ?: return null
    return bitmap.asImageBitmap()
}

private fun loadAvatarBytes(url: String): ByteArray? {
    return when {
        url.startsWith("data:image/") -> {
            val comma = url.indexOf(',')
            if (comma <= 0) return null
            try {
                Base64.decode(url.substring(comma + 1), Base64.DEFAULT)
            } catch (_: Exception) {
                null
            }
        }
        url.startsWith("file://") -> {
            val path = Uri.parse(url).path ?: return null
            File(path).takeIf { it.isFile }?.let { runCatching { it.readBytes() }.getOrNull() }
        }
        url.startsWith("/") -> {
            File(url).takeIf { it.isFile }?.let { runCatching { it.readBytes() }.getOrNull() }
        }
        else -> {
            val request = Request.Builder()
                .url(url)
                .header("Accept", "image/*")
                .build()
            avatarHttpClient.newCall(request).execute().use { response ->
                if (!response.isSuccessful) return null
                response.body?.bytes()
            }
        }
    }
}

private fun loadAvatar(url: String): ImageBitmap? {
    avatarCache.get(url)?.let { return it }
    return try {
        val bytes = loadAvatarBytes(url) ?: return null
        decodeAvatar(bytes)?.also { avatarCache.put(url, it) }
    } catch (e: CancellationException) {
        throw e
    } catch (_: Exception) {
        null
    }
}

/**
 * Circular avatar that renders the user's remote profile picture and falls back to
 * initials while loading, when no URL is set, or when the image cannot be fetched.
 */
@Composable
fun OrionAvatar(
    avatarUrl: String?,
    initials: String,
    contentDescription: String?,
    modifier: Modifier = Modifier,
    size: Dp = 34.dp,
    initialsFontSize: TextUnit = 12.sp,
) {
    val url = validAvatarUrl(avatarUrl)
    val image by produceState<ImageBitmap?>(
        initialValue = url?.let { avatarCache.get(it) },
        key1 = url,
    ) {
        value = if (url == null) {
            null
        } else {
            withContext(Dispatchers.IO) { loadAvatar(url) }
        }
    }

    Box(
        modifier = modifier
            .size(size)
            .clip(CircleShape)
            .background(OrionColors.AvatarTeal),
        contentAlignment = Alignment.Center,
    ) {
        val bitmap = image
        if (bitmap != null) {
            Image(
                bitmap = bitmap,
                contentDescription = contentDescription,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        } else if (initials.isNotBlank()) {
            Text(
                text = initials,
                fontSize = initialsFontSize,
                fontWeight = FontWeight.Bold,
                color = OrionColors.TextPrimary,
            )
        }
    }
}
