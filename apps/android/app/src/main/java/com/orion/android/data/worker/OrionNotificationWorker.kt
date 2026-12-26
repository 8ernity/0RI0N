package com.orion.android.data.worker

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.orion.android.MainActivity
import com.orion.android.R
import com.orion.android.data.repository.OrionRepository
import com.orion.android.data.storage.OrionPreferences
import kotlinx.coroutines.flow.first
import java.util.concurrent.TimeUnit

class OrionNotificationWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val prefs = OrionPreferences(applicationContext)
        if (!prefs.dailyAlertsEnabledFlow.first()) return Result.success()
        if (prefs.getAccessToken().isBlank()) return Result.success()

        return try {
            val repo = OrionRepository(prefs)
            val response = repo.listNotifications(unreadOnly = true)
            val newest = response.items.firstOrNull() ?: return Result.success()
            val lastSeen = prefs.getLastNotifId()
            if (newest.id.isNotBlank() && newest.id != lastSeen) {
                showNotification(
                    title = newest.title.ifBlank { "ORION Alert" },
                    body = newest.message.ifBlank { "New findings or updates are ready." },
                )
                prefs.setLastNotifId(newest.id)
            }
            Result.success()
        } catch (_: Exception) {
            Result.retry()
        }
    }

    private fun showNotification(title: String, body: String) {
        val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channelId = CHANNEL_ID
        val channel = NotificationChannel(
            channelId,
            "ORION Security & Bug Alerts",
            NotificationManager.IMPORTANCE_HIGH,
        ).apply {
            description = "Daily scan alerts, vulnerabilities, and Draft PR updates from ORION."
        }
        manager.createNotificationChannel(channel)

        val intent = Intent(applicationContext, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pendingIntent = PendingIntent.getActivity(
            applicationContext,
            0,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val notification = NotificationCompat.Builder(applicationContext, channelId)
            .setSmallIcon(R.drawable.ic_stat_orion)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .build()

        manager.notify(NOTIFICATION_ID, notification)
    }

    companion object {
        private const val WORK_NAME = "orion_daily_notification_poll"
        private const val CHANNEL_ID = "orion_alerts"
        private const val NOTIFICATION_ID = 41001

        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<OrionNotificationWorker>(6, TimeUnit.HOURS)
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(
                WORK_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                request,
            )
        }
    }
}
