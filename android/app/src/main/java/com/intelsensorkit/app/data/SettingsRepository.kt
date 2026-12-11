package com.intelsensorkit.app.data

import android.content.Context

data class AppSettings(
    val serverUrl: String,
    val token: String,
)

/** Persists the daemon address and API token on the device. */
class SettingsRepository(context: Context) {
    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): AppSettings = AppSettings(
        serverUrl = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL)
            ?: DEFAULT_SERVER_URL,
        token = prefs.getString(KEY_TOKEN, "").orEmpty(),
    )

    fun save(settings: AppSettings) {
        prefs.edit()
            .putString(KEY_SERVER_URL, settings.serverUrl)
            .putString(KEY_TOKEN, settings.token)
            .apply()
    }

    companion object {
        const val DEFAULT_SERVER_URL = "http://10.0.2.2:8787"
        const val PREFS_NAME = "intel_sensor_kit_settings"
        private const val KEY_SERVER_URL = "server_url"
        private const val KEY_TOKEN = "token"
    }
}
