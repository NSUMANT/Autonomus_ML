package com.autonomousml.engine.notifications

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.autonomousml.engine.MainActivity
import com.autonomousml.engine.data.remote.OperationalEventDto
import com.autonomousml.engine.data.remote.isTrainingLifecycleEvent

object TrainingNotifications {
    const val CHANNEL_ID = "training_lifecycle"
    private const val PREFS = "training_notification_delivery"

    fun ensureChannel(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(CHANNEL_ID, "Training updates", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "Training and retraining lifecycle updates"
            })
        }
    }

    fun notifyNewEvents(context: Context, events: List<OperationalEventDto>, initiallyLoaded: Boolean) {
        if (!initiallyLoaded) return
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val known = prefs.getStringSet("seen", emptySet()).orEmpty().toMutableSet()
        if (!prefs.getBoolean("initialized", false)) {
            known.addAll(events.map { it.id })
            prefs.edit().putStringSet("seen", known).putBoolean("initialized", true).apply()
            return
        }
        val manager = context.getSystemService(NotificationManager::class.java)
        ensureChannel(context)
        events.filter(OperationalEventDto::isTrainingLifecycleEvent).forEach { event ->
            if (known.add(event.id) && !event.isRead && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) {
                val intent = Intent(context, MainActivity::class.java)
                    .putExtra(MainActivity.EXTRA_TRAINING_JOB_ID, event.entityId)
                    .putExtra(MainActivity.EXTRA_NOTIFICATION_ID, event.id)
                    .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                val pendingIntent = PendingIntent.getActivity(context, event.id.hashCode(), intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
                val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) android.app.Notification.Builder(context, CHANNEL_ID)
                    else @Suppress("DEPRECATION") android.app.Notification.Builder(context)
                manager.notify(event.id.hashCode(), builder.setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle(event.title).setContentText(event.description).setStyle(android.app.Notification.BigTextStyle().bigText(event.description))
                    .setContentIntent(pendingIntent).setAutoCancel(true).build())
            }
        }
        prefs.edit().putStringSet("seen", known).apply()
    }

    fun dismiss(context: Context, eventId: String) {
        context.getSystemService(NotificationManager::class.java).cancel(eventId.hashCode())
    }

    fun dismissAll(context: Context) {
        context.getSystemService(NotificationManager::class.java).cancelAll()
    }
}
