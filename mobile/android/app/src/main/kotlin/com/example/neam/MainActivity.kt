package com.example.neam

import io.flutter.embedding.android.FlutterActivity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import android.os.Bundle

class MainActivity : FlutterActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel("neam_tickets", "Заявки NEAM", NotificationManager.IMPORTANCE_HIGH)
            channel.description = "Новые заявки и изменения статуса"
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }
}
