package com.intelsensorkit.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.intelsensorkit.app.data.ApiClient
import com.intelsensorkit.app.data.ApiException
import com.intelsensorkit.app.data.AppSettings
import com.intelsensorkit.app.data.Kit
import com.intelsensorkit.app.data.ServerUrl
import com.intelsensorkit.app.data.SettingsRepository
import com.intelsensorkit.app.data.SseClient
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.sse.EventSource
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

data class UiState(
    val settings: AppSettings = AppSettings(
        SettingsRepository.DEFAULT_SERVER_URL,
        "",
    ),
    val kits: List<Kit> = emptyList(),
    val loading: Boolean = false,
    val connected: Boolean = false,
    val busyKit: String? = null,
    val error: String? = null,
)

class KitViewModel(application: Application) : AndroidViewModel(application) {
    private val settingsRepository = SettingsRepository(application)

    private val apiClient = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()
    private val sseClient = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()

    private val api = ApiClient(
        client = apiClient,
        baseUrl = { _state.value.settings.serverUrl },
        token = { _state.value.settings.token },
    )
    private val sse = SseClient(sseClient)

    private val _state = MutableStateFlow(UiState())
    val uiState: StateFlow<UiState> = _state.asStateFlow()

    private var stream: EventSource? = null
    private var streamGeneration = 0

    init {
        val settings = settingsRepository.load()
        _state.update { it.copy(settings = settings) }
        reload(showSpinner = true, connect = true)
    }

    fun refresh() {
        reload(showSpinner = true, connect = true)
    }

    fun saveSettings(serverUrl: String, token: String) {
        val normalized = try {
            ServerUrl.normalize(serverUrl)
        } catch (error: IllegalArgumentException) {
            _state.update { it.copy(error = error.message) }
            return
        }

        val settings = AppSettings(serverUrl = normalized, token = token.trim())
        settingsRepository.save(settings)
        _state.update { it.copy(settings = settings, error = null) }
        disconnect()
        reload(showSpinner = true, connect = true)
    }

    fun clearError() {
        _state.update { it.copy(error = null) }
    }

    fun turnOn(name: String) = runCommand(name) { api.turnOn(name) }

    fun turnOff(name: String) = runCommand(name) { api.turnOff(name) }

    fun setMode(name: String, mode: String) =
        runCommand(name) { api.setMode(name, mode) }

    fun setFan(name: String, fan: String) =
        runCommand(name) { api.setFan(name, fan) }

    fun resync(name: String) =
        runCommand(name) { api.resync(name) }

    fun adjustTarget(kit: Kit, delta: Double) {
        val target = kit.status?.targetTemperature ?: return
        val next = (target + delta).coerceIn(16.0, 30.0)
        if (next == target) return
        runCommand(kit.name) { api.setTemperature(kit.name, next) }
    }

    fun reportUrl(name: String): String = ServerUrl.reportUrl(
        baseUrl = _state.value.settings.serverUrl,
        kitName = name,
        token = _state.value.settings.token,
    )

    private fun reload(showSpinner: Boolean, connect: Boolean) {
        if (showSpinner) {
            _state.update { it.copy(loading = true, error = null) }
        }

        viewModelScope.launch {
            try {
                val kits = withContext(Dispatchers.IO) { api.fetchKits() }
                _state.update {
                    it.copy(kits = kits, loading = false, error = null)
                }
                if (connect) {
                    startStream()
                }
            } catch (error: Throwable) {
                val message = describe(error)
                _state.update {
                    it.copy(
                        loading = false,
                        connected = false,
                        error = message,
                    )
                }
            }
        }
    }

    private fun runCommand(name: String, command: () -> Unit) {
        _state.update { it.copy(busyKit = name, error = null) }
        viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    command()
                    api.fetchKits()
                }.let { kits ->
                    _state.update { it.copy(kits = kits) }
                }
            } catch (error: Throwable) {
                _state.update { it.copy(error = describe(error)) }
            } finally {
                _state.update {
                    if (it.busyKit == name) it.copy(busyKit = null) else it
                }
            }
        }
    }

    private fun startStream() {
        disconnect()
        val generation = ++streamGeneration
        val settings = _state.value.settings

        stream = sse.open(
            baseUrl = settings.serverUrl,
            token = settings.token,
            listener = object : SseClient.Listener {
                override fun onOpen() {
                    if (generation == streamGeneration) {
                        _state.update { it.copy(connected = true) }
                    }
                }

                override fun onSnapshot(kits: List<Kit>) {
                    if (generation == streamGeneration) {
                        _state.update {
                            it.copy(kits = kits, connected = true, error = null)
                        }
                    }
                }

                override fun onUpdate(kit: Kit) {
                    if (generation == streamGeneration) {
                        _state.update { current ->
                            val merged = current.kits.map {
                                if (it.name == kit.name) kit else it
                            }
                            if (merged.any { it.name == kit.name }) {
                                current.copy(kits = merged)
                            } else {
                                current.copy(kits = current.kits + kit)
                            }
                        }
                    }
                }

                override fun onError(error: Throwable) {
                    if (generation != streamGeneration) return
                    _state.update { it.copy(connected = false) }
                    viewModelScope.launch {
                        delay(5_000)
                        if (generation == streamGeneration && !_state.value.connected) {
                            startStream()
                        }
                    }
                }
            },
        )
    }

    private fun disconnect() {
        streamGeneration++
        stream?.cancel()
        stream = null
        _state.update { it.copy(connected = false) }
    }

    override fun onCleared() {
        disconnect()
        apiClient.dispatcher.executorService.shutdown()
        apiClient.connectionPool.evictAll()
        sseClient.dispatcher.executorService.shutdown()
        sseClient.connectionPool.evictAll()
        super.onCleared()
    }

    private fun describe(error: Throwable): String = when (error) {
        is ApiException -> "Server error ${error.statusCode}: ${error.message}"
        else -> error.message ?: error.javaClass.simpleName
    }
}
