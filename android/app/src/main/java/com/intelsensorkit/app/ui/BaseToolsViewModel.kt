package com.intelsensorkit.app.ui

import android.app.Application
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.intelsensorkit.app.data.AtTerminator
import com.intelsensorkit.app.data.AtResponse
import com.intelsensorkit.app.data.AtTransport
import com.intelsensorkit.app.data.AtUdpSession
import com.intelsensorkit.app.data.BaseTools
import com.intelsensorkit.app.data.BaseToolsClient
import com.intelsensorkit.app.data.BaseWebLogin
import com.intelsensorkit.app.data.WifiNetwork
import java.io.IOException
import java.net.InetAddress
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class BaseToolsState(
    val host: String = BaseTools.DEFAULT_HOST,
    val atPort: String = BaseTools.AT_PORT.toString(),
    val username: String = "admin",
    val password: String = "",
    val busy: Boolean = false,
    val message: String? = null,
    val error: String? = null,
    val atResponse: String? = null,
    val atCommand: String = "HF-A11ASSISTHREAD",
    val atTerminator: AtTerminator = AtTerminator.CR,
    val atTransport: AtTransport = AtTransport.UDP,
    val atBroadcast: Boolean = false,
    val atOutput: String = "",
    val lastSource: String? = null,
    val autoAck: Boolean = true,
    val atModeReady: Boolean = false,
    val firmwareName: String? = null,
    val firmwareSize: Long = 0,
    val firmwareData: ByteArray? = null,
    val wifiSsid: String = "",
    val wifiPassword: String = "",
    val wifiSecurity: Int = BaseTools.DEFAULT_SECURITY,
    val wifiEncryption: Int = BaseTools.DEFAULT_ENCRYPTION,
    val wifiMac: String? = null,
    val wifiNetworks: List<WifiNetwork> = emptyList(),
    val wifiAck: String? = null,
)

class BaseToolsViewModel(application: Application) : AndroidViewModel(application) {
    private val client = BaseToolsClient()
    private val _state = MutableStateFlow(BaseToolsState())
    val state: StateFlow<BaseToolsState> = _state.asStateFlow()

    private var atSession: AtUdpSession? = null
    private var atSessionKey: String? = null

    fun setHost(value: String) {
        closeAtSession()
        _state.update { it.copy(host = value, error = null) }
    }

    fun setAtPort(value: String) {
        closeAtSession()
        _state.update { it.copy(atPort = value, error = null) }
    }

    fun setAtCommand(value: String) {
        _state.update { it.copy(atCommand = value, error = null) }
    }

    fun setAtTerminator(value: AtTerminator) {
        _state.update { it.copy(atTerminator = value, error = null) }
    }

    fun setAtTransport(value: AtTransport) {
        closeAtSession()
        _state.update {
            it.copy(
                atTransport = value,
                atBroadcast = if (value == AtTransport.TCP) false else it.atBroadcast,
                error = null,
            )
        }
    }

    fun setAtBroadcast(value: Boolean) {
        _state.update { it.copy(atBroadcast = value, error = null) }
    }

    fun setAutoAck(value: Boolean) {
        _state.update { it.copy(autoAck = value, error = null) }
    }

    fun clearAtOutput() {
        _state.update { it.copy(atOutput = "") }
    }

    private fun closeAtSession() {
        atSession?.close()
        atSession = null
        atSessionKey = null
        _state.update { it.copy(lastSource = null) }
    }

    private fun ensureAtSession(port: Int): AtUdpSession {
        val key = port.toString()
        if (atSession == null || atSessionKey != key) {
            atSession?.close()
            atSession = client.openUdpSession(port)
            atSessionKey = key
        }
        return atSession ?: error("AT session unavailable")
    }

    private fun atPort(): Int =
        _state.value.atPort.trim().toIntOrNull()
            ?.takeIf { it in 1..65535 }
            ?: BaseTools.AT_PORT

    fun setUsername(value: String) {
        _state.update { it.copy(username = value, error = null) }
    }

    fun setPassword(value: String) {
        _state.update { it.copy(password = value, error = null) }
    }

    fun clearMessages() {
        _state.update { it.copy(message = null, error = null) }
    }

    fun setWifiSsid(value: String) {
        _state.update { it.copy(wifiSsid = value, error = null) }
    }

    fun setWifiPassword(value: String) {
        _state.update { it.copy(wifiPassword = value, error = null) }
    }

    fun setWifiSecurity(value: Int) {
        _state.update { it.copy(wifiSecurity = value, error = null) }
    }

    fun setWifiEncryption(value: Int) {
        _state.update { it.copy(wifiEncryption = value, error = null) }
    }

    fun scanWifi() {
        if (_state.value.busy) return
        _state.update {
            it.copy(busy = true, message = null, error = null, wifiAck = null)
        }
        viewModelScope.launch {
            try {
                val host = BaseTools.normalizeHost(_state.value.host)
                    .substringBefore(':')
                val discovery = withContext(Dispatchers.IO) {
                    client.discoverBase(host)
                }
                if (discovery == null) {
                    _state.update {
                        it.copy(
                            busy = false,
                            error = "No discovery reply at $host:${BaseTools.AT_PORT}. " +
                                "Connect the phone to the base AP (10.10.100.x) " +
                                "and set the base address to ${BaseTools.DEFAULT_HOST}.",
                        )
                    }
                    return@launch
                }
                val mac = BaseTools.parseMac(discovery.mac)
                val networks = withContext(Dispatchers.IO) {
                    client.scanWifi(host, mac)
                }
                _state.update {
                    it.copy(
                        busy = false,
                        wifiMac = discovery.mac,
                        wifiNetworks = networks,
                        message = if (networks.isEmpty()) {
                            null
                        } else {
                            "Found ${networks.size} network(s)"
                        },
                        error = if (networks.isEmpty()) {
                            "No networks returned. The base may still be " +
                                "booting; wait a few seconds and scan again."
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update { it.copy(busy = false, error = describe(error)) }
            }
        }
    }

    fun joinWifi() {
        if (_state.value.busy) return
        val ssid = _state.value.wifiSsid.trim()
        val password = _state.value.wifiPassword
        if (ssid.isEmpty()) {
            _state.update { it.copy(error = "Enter the Wi-Fi SSID") }
            return
        }
        if (_state.value.wifiSecurity != 0 && password.isEmpty()) {
            _state.update { it.copy(error = "Enter the Wi-Fi password") }
            return
        }
        _state.update {
            it.copy(busy = true, message = null, error = null, wifiAck = null)
        }
        viewModelScope.launch {
            try {
                val host = BaseTools.normalizeHost(_state.value.host)
                    .substringBefore(':')
                val discovery = withContext(Dispatchers.IO) {
                    client.discoverBase(host)
                }
                if (discovery == null) {
                    _state.update {
                        it.copy(
                            busy = false,
                            error = "No discovery reply at $host:${BaseTools.AT_PORT}. " +
                                "Check the base AP and address.",
                        )
                    }
                    return@launch
                }
                val mac = BaseTools.parseMac(discovery.mac)
                val result = withContext(Dispatchers.IO) {
                    client.joinWifi(
                        host = host,
                        mac = mac,
                        ssid = ssid,
                        password = password,
                        security = _state.value.wifiSecurity,
                        encryption = _state.value.wifiEncryption,
                    )
                }
                _state.update {
                    it.copy(
                        busy = false,
                        wifiMac = discovery.mac,
                        wifiAck = result.ackHex,
                        message = if (result.ok) {
                            "Join ACK received. The base is switching to STA; " +
                                "reconnect the phone to $ssid."
                        } else {
                            null
                        },
                        error = if (result.ok) null else result.message,
                        wifiPassword = if (result.ok) "" else it.wifiPassword,
                    )
                }
            } catch (error: Throwable) {
                _state.update { it.copy(busy = false, error = describe(error)) }
            }
        }
    }

    private suspend fun discoverOnly(session: AtUdpSession): String? {
        val payload = BaseTools.atPayload("HF-A11ASSISTHREAD", AtTerminator.NONE)
        val host = BaseTools.normalizeHost(_state.value.host).substringBefore(':')
        val unicast = withContext(Dispatchers.IO) {
            session.send(
                payload = payload,
                timeoutMillis = 800,
                address = InetAddress.getByName(host),
                collectAll = false,
            )
        }
        var source = unicast.firstOrNull()?.source
        if (source != null) {
            appendAt("HF-A11ASSISTHREAD", unicast)
        } else if (_state.value.atBroadcast) {
            val broadcast = withContext(Dispatchers.IO) {
                session.send(
                    payload = payload,
                    timeoutMillis = 1_200,
                    address = InetAddress.getByName("255.255.255.255"),
                    collectAll = false,
                    filterSource = false,
                )
            }
            source = broadcast.firstOrNull()?.source
            appendAt("HF-A11ASSISTHREAD (broadcast)", broadcast)
        } else {
            appendAt(
                "HF-A11ASSISTHREAD",
                listOf(
                    AtResponse(
                        host,
                        "no reply; broadcast fallback is off",
                        comment = true,
                    ),
                ),
            )
        }
        if (source != null) {
            _state.update { it.copy(lastSource = source) }
        }
        return source
    }

    private suspend fun prepareAt(session: AtUdpSession): String? {
        val source = discoverOnly(session) ?: return null
        val handshake = withContext(Dispatchers.IO) {
            session.send(
                payload = BaseTools.atPayload("+ok", AtTerminator.NONE),
                timeoutMillis = 250,
                address = InetAddress.getByName(source),
                collectAll = true,
            )
        }
        delay(50)
        _state.update { it.copy(atModeReady = true) }
        val detail = if (handshake.isEmpty()) {
            "sent; no reply"
        } else {
            "handshake reply discarded: " +
                handshake.joinToString(" | ") { it.text }
        }
        appendAt(
            "+ok (handshake)",
            listOf(AtResponse(source, detail, comment = true)),
        )
        return source
    }

    private fun newAtSession(): AtUdpSession {
        atSession?.close()
        atSession = client.openUdpSession(atPort())
        atSessionKey = atPort().toString()
        return atSession ?: error("AT session unavailable")
    }

    private suspend fun sendOnCurrentSession(
        command: String,
        terminator: AtTerminator,
        collectAll: Boolean = false,
        timeoutMillis: Int = 1_500,
    ): List<AtResponse> {
        val source = _state.value.lastSource ?: return emptyList()
        val session = ensureAtSession(atPort())
        return withContext(Dispatchers.IO) {
            session.send(
                payload = BaseTools.atPayload(command, terminator),
                timeoutMillis = timeoutMillis,
                address = InetAddress.getByName(source),
                collectAll = collectAll,
            )
        }
    }

    private suspend fun sendAtWithFreshHandshake(
        command: String,
        terminator: AtTerminator,
        collectAll: Boolean = false,
        timeoutMillis: Int = 1_500,
    ): List<AtResponse> {
        val payload = BaseTools.atPayload(command, terminator)
        val session = newAtSession()
        val source = discoverOnly(session) ?: return emptyList()
        val handshake = withContext(Dispatchers.IO) {
            session.send(
                payload = BaseTools.atPayload("+ok", AtTerminator.NONE),
                timeoutMillis = 250,
                address = InetAddress.getByName(source),
                collectAll = true,
            )
        }
        delay(50)
        val responses = withContext(Dispatchers.IO) {
            session.send(
                payload = payload,
                timeoutMillis = timeoutMillis,
                address = InetAddress.getByName(source),
                collectAll = collectAll,
            )
        }
        _state.update { it.copy(lastSource = source, atModeReady = true) }
        val detail = if (handshake.isEmpty()) {
            "sent; no reply"
        } else {
            "handshake reply discarded: " +
                handshake.joinToString(" | ") { it.text }
        }
        appendAt(
            "+ok (handshake)",
            listOf(AtResponse(source, detail, comment = true)),
        )
        return responses
    }

    fun discover() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val session = ensureAtSession(atPort())
                val source = if (_state.value.autoAck) {
                    prepareAt(session)
                } else {
                    discoverOnly(session)
                }
                _state.update {
                    it.copy(
                        busy = false,
                        message = when {
                            source == null -> null
                            _state.value.autoAck -> "Discovery and +ok sent; AT mode ready"
                            else -> "Discovery reply from $source; tap +ok now"
                        },
                        error = if (source == null) {
                            "No discovery reply. Check the base AP and UDP " +
                                it.atPort
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun acknowledge() {
        if (_state.value.busy) return
        val source = _state.value.lastSource
        if (source == null) {
            _state.update { it.copy(error = "Run Discover first, then tap +ok") }
            return
        }
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val session = ensureAtSession(atPort())
                withContext(Dispatchers.IO) {
                    session.sendOnly(
                        BaseTools.atPayload("+ok", AtTerminator.NONE),
                        InetAddress.getByName(source),
                    )
                }
                delay(100)
                appendAt(
                    "+ok (silent)",
                    listOf(AtResponse(source, "sent; no reply expected", comment = true)),
                )
                _state.update {
                    it.copy(
                        busy = false,
                        atModeReady = true,
                        message = "AT mode ready on $source",
                        error = null,
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun sendAtCommand() {
        if (_state.value.busy) return
        val request = _state.value.atCommand.trim()
        if (request.isEmpty()) {
            _state.update { it.copy(error = "Type an AT command first") }
            return
        }
        if (request.equals("HF-A11ASSISTHREAD", ignoreCase = true)) {
            discover()
            return
        }
        if (request.equals("+ok", ignoreCase = true)) {
            acknowledge()
            return
        }
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val transport = _state.value.atTransport
                if (transport == AtTransport.TCP) {
                    val responses = withContext(Dispatchers.IO) {
                        client.sendAtCommand(
                            host = _state.value.host,
                            command = request,
                            port = atPort(),
                            terminator = _state.value.atTerminator,
                            transport = AtTransport.TCP,
                        )
                    }
                    appendAt(request, responses)
                    _state.update {
                        it.copy(
                            busy = false,
                            message = "Received ${responses.size} response(s)",
                            error = if (responses.isEmpty()) "No response" else null,
                        )
                    }
                    return@launch
                }
                val collectAll = request.equals("AT+H", ignoreCase = true)
                val timeoutMillis = if (collectAll) 4_000 else 1_500
                val direct = _state.value.atModeReady && _state.value.lastSource != null
                val responses = if (direct) {
                    sendOnCurrentSession(
                        request,
                        _state.value.atTerminator,
                        collectAll = collectAll,
                        timeoutMillis = timeoutMillis,
                    )
                } else {
                    sendAtWithFreshHandshake(
                        request,
                        _state.value.atTerminator,
                        collectAll = collectAll,
                        timeoutMillis = timeoutMillis,
                    )
                }
                appendAt(request, responses)
                if (responses.isEmpty()) {
                    _state.update {
                        it.copy(
                            busy = false,
                            atModeReady = false,
                            error = if (direct) {
                                "No response; the AT window expired. " +
                                    "Tap Discover then +ok again, or enable Auto +ok."
                            } else {
                                "No response from ${it.host}:${it.atPort}"
                            },
                        )
                    }
                    return@launch
                }
                val text = responses.firstOrNull()?.text.orEmpty()
                val rejected = text.trim().startsWith("+ERR")
                val parsedLogin = BaseTools.parseAtWebu(text)
                val reboot = request.equals("AT+Z", ignoreCase = true)
                if (reboot) {
                    closeAtSession()
                }
                _state.update {
                    it.copy(
                        busy = false,
                        lastSource = if (reboot) null else it.lastSource,
                        atModeReady = if (reboot) {
                            false
                        } else if (rejected && direct) {
                            false
                        } else {
                            it.atModeReady
                        },
                        username = parsedLogin?.username ?: it.username,
                        password = parsedLogin?.password ?: it.password,
                        message = if (rejected) null else {
                            "Received ${responses.size} response(s)"
                        },
                        error = if (rejected) {
                            "$request returned ${text.trim()}" +
                                if (direct) {
                                    "; tap Discover then +ok and retry"
                                } else {
                                    ""
                                }
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    private fun appendAt(request: String, responses: List<AtResponse>) {
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        val body = if (responses.isEmpty()) {
            "No response"
        } else {
            responses.joinToString("\n") { response ->
                if (response.comment) {
                    "// ${response.text}"
                } else {
                    "${response.source}: ${response.text}"
                }
            }
        }
        val block = "[$stamp] > $request\n$body\n\n"
        _state.update {
            it.copy(atOutput = (it.atOutput + block).takeLast(20_000))
        }
    }

    fun rebootModule() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val responses = if (
                    _state.value.atModeReady && _state.value.lastSource != null
                ) {
                    sendOnCurrentSession("AT+Z", AtTerminator.CR)
                } else {
                    sendAtWithFreshHandshake("AT+Z", AtTerminator.CR)
                }
                appendAt("AT+Z", responses)
                val rejected = responses.firstOrNull()?.text?.trim()?.startsWith("+ERR") == true
                if (!rejected) {
                    closeAtSession()
                }
                _state.update {
                    it.copy(
                        busy = false,
                        atModeReady = !rejected,
                        message = if (rejected) {
                            null
                        } else {
                            "AT+Z sent; the module is rebooting"
                        },
                        error = if (rejected) {
                            "AT+Z rejected: ${responses.firstOrNull()?.text.orEmpty()}"
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun login(): BaseWebLogin =
        BaseWebLogin(_state.value.username.trim(), _state.value.password)

    fun webUrl(): String = BaseTools.webUrl(_state.value.host)

    fun queryWebLogin() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val raw = withContext(Dispatchers.IO) {
                    if (_state.value.atTransport == AtTransport.UDP) {
                        if (_state.value.atModeReady && _state.value.lastSource != null) {
                            sendOnCurrentSession("AT+WEBU", AtTerminator.CR)
                        } else {
                            sendAtWithFreshHandshake("AT+WEBU", AtTerminator.CR)
                        }.firstOrNull()?.text
                    } else {
                        client.queryWebLogin(_state.value.host, atPort())
                    }
                }
                if (raw == null) {
                    _state.update {
                        it.copy(
                            busy = false,
                            atResponse = null,
                            error = "No AT+WEBU response. The discovery/+ok " +
                                "handshake failed, or the command is not enabled.",
                        )
                    }
                    return@launch
                }
                appendAt(
                    "AT+WEBU",
                    listOf(
                        AtResponse(
                            _state.value.lastSource ?: _state.value.host,
                            raw,
                        ),
                    ),
                )
                val login = BaseTools.parseAtWebu(raw)
                val rejected = raw.trim().startsWith("+ERR")
                _state.update {
                    it.copy(
                        busy = false,
                        atResponse = raw.trim(),
                        username = login?.username ?: it.username,
                        password = login?.password ?: it.password,
                        message = if (login != null) {
                            "Read web login; tap Show to view the password"
                        } else {
                            "Module replied, but the response was not a login"
                        },
                        error = if (rejected) {
                            "AT+WEBU query rejected: ${raw.trim()}"
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun setWebLogin() {
        if (_state.value.busy) return
        val login = login()
        if (login.username.isBlank()) {
            _state.update { it.copy(error = "Web username is required") }
            return
        }
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val raw = withContext(Dispatchers.IO) {
                    if (_state.value.atTransport == AtTransport.UDP) {
                        if (_state.value.atModeReady && _state.value.lastSource != null) {
                            sendOnCurrentSession(
                                "AT+WEBU=${login.username},${login.password}",
                                AtTerminator.CR,
                            )
                        } else {
                            sendAtWithFreshHandshake(
                                "AT+WEBU=${login.username},${login.password}",
                                AtTerminator.CR,
                            )
                        }.firstOrNull()?.text
                    } else {
                        client.setWebLogin(
                            _state.value.host,
                            login,
                            atPort(),
                        )
                    }
                }
                if (raw == null) {
                    _state.update {
                        it.copy(
                            busy = false,
                            error = "No AT response. The discovery/+ok " +
                                "handshake failed; the web login was not changed.",
                        )
                    }
                    return@launch
                }
                appendAt(
                    "AT+WEBU=...",
                    listOf(
                        AtResponse(
                            _state.value.lastSource ?: _state.value.host,
                            raw,
                        ),
                    ),
                )
                val verifyRaw = withContext(Dispatchers.IO) {
                    if (_state.value.atModeReady && _state.value.lastSource != null) {
                        sendOnCurrentSession("AT+WEBU", AtTerminator.CR)
                    } else {
                        sendAtWithFreshHandshake("AT+WEBU", AtTerminator.CR)
                    }.firstOrNull()?.text
                }
                val confirmed = BaseTools.parseAtWebu(raw) == login ||
                    BaseTools.parseAtWebu(verifyRaw.orEmpty()) == login
                appendAt(
                    "AT+WEBU (verify)",
                    listOf(
                        AtResponse(
                            _state.value.lastSource ?: _state.value.host,
                            verifyRaw ?: "No response",
                        ),
                    ),
                )
                _state.update {
                    it.copy(
                        busy = false,
                        atResponse = verifyRaw ?: raw.trim(),
                        message = if (confirmed) {
                            if (raw.trim().startsWith("+ERR")) {
                                "Module returned ${raw.trim()}, but the new login " +
                                    "is confirmed; reboot with AT+Z"
                            } else {
                                "Web login updated; reboot with AT+Z"
                            }
                        } else {
                            null
                        },
                        error = if (!confirmed) {
                            "Module did not confirm the web login change " +
                                "(set=${raw.trim()}, " +
                                "query=${verifyRaw?.trim() ?: "no response"})"
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun resetWebLogin() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val raw = withContext(Dispatchers.IO) {
                    if (_state.value.atTransport == AtTransport.UDP) {
                        sendAtWithFreshHandshake(
                            "AT+WEBU=admin,admin",
                            AtTerminator.CR,
                        ).firstOrNull()?.text
                    } else {
                        client.setWebLogin(
                            _state.value.host,
                            BaseWebLogin("admin", "admin"),
                            atPort(),
                        )
                    }
                }
                if (raw == null) {
                    _state.update {
                        it.copy(
                            busy = false,
                            error = "No AT response. The web login was not changed.",
                        )
                    }
                    return@launch
                }
                _state.update {
                    it.copy(
                        busy = false,
                        username = "admin",
                        password = "admin",
                        atResponse = raw.trim(),
                        message = if (raw.trim().startsWith("+ERR")) {
                            null
                        } else {
                            "Requested web login reset to admin/admin"
                        },
                        error = if (raw.trim().startsWith("+ERR")) {
                            "Module rejected the web login reset: ${raw.trim()}"
                        } else {
                            null
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun checkWebLogin() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    client.checkWebLogin(_state.value.host, login())
                }
                _state.update {
                    it.copy(
                        busy = false,
                        message = result.message,
                        error = if (result.ok) null else result.message,
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun downloadFirmware() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val data = withContext(Dispatchers.IO) {
                    client.downloadFirmware()
                }
                _state.update {
                    it.copy(
                        busy = false,
                        firmwareName = BaseTools.FIRMWARE_FILENAME,
                        firmwareSize = data.size.toLong(),
                        firmwareData = data,
                        message = "Downloaded ${BaseTools.FIRMWARE_FILENAME}",
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun loadFirmware(uri: Uri) {
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val resolver = getApplication<Application>().contentResolver
                val data = withContext(Dispatchers.IO) {
                    val name = resolver.query(
                        uri,
                        arrayOf(OpenableColumns.DISPLAY_NAME),
                        null,
                        null,
                        null,
                    )?.use { cursor ->
                        if (cursor.moveToFirst()) cursor.getString(0) else null
                    } ?: "firmware.bin"
                    val bytes = resolver.openInputStream(uri)?.use { it.readBytes() }
                        ?: throw IOException("cannot open selected file")
                    name to bytes
                }
                val (name, bytes) = data
                if (bytes.size > BaseTools.MAX_FIRMWARE_BYTES) {
                    throw IOException(
                        "firmware is too large (${bytes.size} bytes); maximum is " +
                            "${BaseTools.MAX_FIRMWARE_BYTES}",
                    )
                }
                _state.update {
                    it.copy(
                        busy = false,
                        firmwareName = name,
                        firmwareSize = bytes.size.toLong(),
                        firmwareData = bytes,
                        message = "Loaded $name",
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    fun uploadFirmware() {
        if (_state.value.busy) return
        val data = _state.value.firmwareData ?: run {
            _state.update { it.copy(error = "Choose or download a firmware file first") }
            return
        }
        _state.update { it.copy(busy = true, message = null, error = null) }
        viewModelScope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    client.uploadFirmware(_state.value.host, data, login())
                }
                _state.update {
                    it.copy(
                        busy = false,
                        message = if (result.ok) {
                            "Upload accepted. The base should reboot; wait and " +
                                "then reopen iweb.html."
                        } else if (result.likelyReboot) {
                            "Connection closed after upload. The base may be " +
                                "rebooting: ${result.message}"
                        } else {
                            "Upload was not accepted (HTTP ${result.statusCode ?: "?"}): " +
                                result.message
                        },
                        error = if (result.ok || result.likelyReboot) {
                            null
                        } else {
                            result.message
                        },
                    )
                }
            } catch (error: Throwable) {
                _state.update {
                    it.copy(busy = false, error = describe(error))
                }
            }
        }
    }

    override fun onCleared() {
        atSession?.close()
        atSession = null
        super.onCleared()
    }

    private fun describe(error: Throwable): String =
        error.message ?: error.javaClass.simpleName
}
