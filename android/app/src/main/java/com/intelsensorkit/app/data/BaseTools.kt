package com.intelsensorkit.app.data

import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.net.SocketTimeoutException
import java.util.concurrent.TimeUnit
import okhttp3.Credentials
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody

data class BaseWebLogin(
    val username: String,
    val password: String,
)

enum class AtTerminator(val suffix: String) {
    NONE(""),
    CR("\r"),
    CRLF("\r\n"),
}

enum class AtTransport {
    UDP,
    TCP,
}

data class AtResponse(
    val source: String,
    val text: String,
    val comment: Boolean = false,
)

data class BaseDiscovery(
    val ip: String,
    val mac: String,
    val model: String,
)

data class WifiNetwork(
    val ssid: String,
    val security: Int,
    val encryption: Int,
    val rssi: Int,
)

data class WifiJoinResult(
    val ok: Boolean,
    val ackHex: String?,
    val message: String,
)

/**
 * A long-lived UDP socket for the discovery handshake.
 *
 * HF modules can require `HF-A11ASSISTHREAD`, then `+ok`, then the actual AT
 * command on the *same* source port and within a short timeout. Reusing this
 * object keeps that port and target.
 */
class AtUdpSession internal constructor(
    private val socket: DatagramSocket,
    private val port: Int,
) : Closeable {
    fun send(
        payload: ByteArray,
        timeoutMillis: Int,
        address: InetAddress,
        collectAll: Boolean = false,
        filterSource: Boolean = true,
    ): List<AtResponse> {
        require(timeoutMillis > 0) { "timeout must be positive" }
        val results = mutableListOf<AtResponse>()
        val deadline = System.currentTimeMillis() + timeoutMillis
        socket.send(DatagramPacket(payload, payload.size, address, port))
        while (true) {
            val remaining = deadline - System.currentTimeMillis()
            if (remaining <= 0) break
            socket.soTimeout = remaining.toInt().coerceAtLeast(1)
            val buffer = ByteArray(2048)
            val packet = DatagramPacket(buffer, buffer.size)
            try {
                socket.receive(packet)
            } catch (_: SocketTimeoutException) {
                break
            }
            if (filterSource && packet.address != address) continue
            val text = String(
                packet.data,
                0,
                packet.length,
                Charsets.UTF_8,
            ).trim()
            if (text.isNotEmpty()) {
                results += AtResponse(
                    source = packet.address.hostAddress ?: "unknown",
                    text = text,
                )
            }
            if (!collectAll && results.isNotEmpty()) break
        }
        return results
    }

    /** Send without waiting for a reply (used for the silent `+ok` step). */
    fun sendOnly(payload: ByteArray, address: InetAddress) {
        socket.send(DatagramPacket(payload, payload.size, address, port))
    }

    override fun close() {
        socket.close()
    }
}

data class WebLoginCheck(
    val ok: Boolean,
    val statusCode: Int,
    val message: String,
)

data class FirmwareUploadResult(
    val ok: Boolean,
    val statusCode: Int?,
    val message: String,
    val likelyReboot: Boolean,
)

/**
 * Pure and network helpers for the HPA-4911 base (HF-LPB100 module).
 *
 * The unit's web server uses HTTP Basic auth. Its firmware page is a normal
 * multipart form with `CMD=SW_UPLOAD` and a `files` part. The optional web
 * login can be read or reset over the module's AT interface when that
 * interface is enabled.
 */
object BaseTools {
    const val DEFAULT_HOST = "10.10.100.254"
    const val MODULE_HOST = "10.10.100.100"
    const val AT_PORT = 48899
    const val FIRMWARE_FILENAME = "HPA-4911-WEB.bin"
    const val FIRMWARE_URL =
        "http://downloads.solidmation.com/HPA-4911-WEB.bin"
    const val MAX_FIRMWARE_BYTES = 8 * 1024 * 1024
    const val USER_AGENT = "IntelSensorKit/0.1"

    // Binary Solidmation/Habeetat protocol (UDP 20910).
    const val PROTOCOL_PORT = 20910
    const val JOIN_COMMAND = 161
    const val ACK_COMMAND = 0x80
    const val SUBCMD_JOIN = 3
    const val SUBCMD_SCAN = 5
    const val SUBCMD_SCAN_RESPONSE = 6
    const val DEFAULT_SECURITY = 3 // WPA2
    const val DEFAULT_ENCRYPTION = 4 // AES

    fun normalizeHost(raw: String): String {
        val value = raw.trim()
        require(value.isNotEmpty()) { "base address is required" }
        val withoutScheme = value
            .removePrefix("http://")
            .removePrefix("https://")
            .trimEnd('/')
        val host = withoutScheme.substringBefore('/')
        require(host.isNotBlank()) { "base address needs a host" }
        return host
    }

    fun webUrl(host: String): String =
        "http://${normalizeHost(host)}/iweb.html"

    fun uploadUrl(host: String): String =
        "http://${normalizeHost(host)}/data_success.html"

    fun atQuery(): ByteArray = "AT+WEBU\r".toByteArray(Charsets.US_ASCII)

    fun atPayload(command: String, terminator: AtTerminator): ByteArray =
        (command + terminator.suffix).toByteArray(Charsets.US_ASCII)

    fun atSet(username: String, password: String): ByteArray {
        require(',' !in username) { "web username must not contain a comma" }
        return "AT+WEBU=$username,$password\r".toByteArray(Charsets.US_ASCII)
    }

    fun parseAtWebu(raw: String): BaseWebLogin? {
        val line = raw.lineSequence()
            .map { it.trim() }
            .firstOrNull { it.startsWith("+ok=") }
            ?: return null
        val body = line.removePrefix("+ok=")
        val separator = body.indexOf(',')
        if (separator <= 0) return null
        return BaseWebLogin(
            username = body.substring(0, separator),
            password = body.substring(separator + 1),
        )
    }

    fun parseMac(raw: String): ByteArray {
        val hex = raw.replace(":", "").replace("-", "").replace(".", "").trim()
        require(
            hex.length == 12 &&
                hex.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' },
        ) { "invalid MAC: $raw" }
        return ByteArray(6) { index ->
            hex.substring(index * 2, index * 2 + 2).toInt(16).toByte()
        }
    }

    fun normalizeMac(raw: String): String =
        parseMac(raw).joinToString(":") { "%02X".format(it.toInt() and 0xFF) }

    fun parseDiscovery(raw: String): BaseDiscovery? {
        val parts = raw.trim().split(',')
        val mac = parts.firstOrNull { part ->
            val hex = part.replace(":", "").replace("-", "").replace(".", "").trim()
            hex.length == 12 &&
                hex.all { it.isDigit() || it.lowercaseChar() in 'a'..'f' }
        } ?: return null
        val ip = parts.firstOrNull {
            it.matches(Regex("\\d{1,3}(\\.\\d{1,3}){3}"))
        }.orEmpty()
        val model = parts.firstOrNull {
            it.isNotBlank() &&
                it != mac &&
                it != ip &&
                !it.equals("HF-A11ASSISTHREAD", ignoreCase = true)
        } ?: "HPA-4911"
        return BaseDiscovery(ip = ip, mac = normalizeMac(mac), model = model)
    }

    fun buildHeader(mac: ByteArray, command: Int, sequence: Int = 1): ByteArray {
        require(mac.size == 6) { "MAC must be 6 bytes" }
        require(sequence in 0..255) { "sequence out of range" }
        val packet = ByteArray(17)
        mac.copyInto(packet, destinationOffset = 7)
        packet[13] = sequence.toByte()
        packet[16] = command.toByte()
        return packet
    }

    fun buildScanPacket(mac: ByteArray, sequence: Int = 1): ByteArray =
        buildHeader(mac, JOIN_COMMAND, sequence) +
            byteArrayOf(SUBCMD_SCAN.toByte())

    fun buildJoinPacket(
        mac: ByteArray,
        ssid: String,
        password: String,
        security: Int = DEFAULT_SECURITY,
        encryption: Int = DEFAULT_ENCRYPTION,
        sequence: Int = 1,
    ): ByteArray {
        require(ssid.isNotBlank()) { "SSID is required" }
        require(security in 0..255) { "security out of range" }
        require(encryption in 0..255) { "encryption out of range" }
        val ssidBytes = ssid.toByteArray(Charsets.UTF_8).copyOf(33)
        val keyBytes = password.toByteArray(Charsets.UTF_8).copyOf(33)
        val payload = ByteArray(1 + 33 + 1 + 1 + 33)
        payload[0] = SUBCMD_JOIN.toByte()
        ssidBytes.copyInto(payload, destinationOffset = 1)
        payload[34] = security.toByte()
        payload[35] = encryption.toByte()
        keyBytes.copyInto(payload, destinationOffset = 36)
        return buildHeader(mac, JOIN_COMMAND, sequence) + payload
    }

    fun parseScanResponse(data: ByteArray): WifiNetwork? {
        if (data.size < 54) return null
        if ((data[16].toInt() and 0xFF) != JOIN_COMMAND) return null
        if ((data[17].toInt() and 0xFF) != SUBCMD_SCAN_RESPONSE) return null
        val ssid = String(data, 18, 32, Charsets.UTF_8)
            .trimEnd('\u0000')
            .trim()
        if (ssid.isEmpty()) return null
        return WifiNetwork(
            ssid = ssid,
            security = data[51].toInt() and 0xFF,
            encryption = data[52].toInt() and 0xFF,
            rssi = data[53].toInt() and 0xFF,
        )
    }

    fun isAck(data: ByteArray, sequence: Int? = null): Boolean {
        if (data.size != 17) return false
        if ((data[16].toInt() and 0xFF) != ACK_COMMAND) return false
        return sequence == null || (data[13].toInt() and 0xFF) == sequence
    }

    fun hex(data: ByteArray): String =
        data.joinToString(" ") { "%02x".format(it.toInt() and 0xFF) }

    fun multipartBody(
        data: ByteArray,
        boundary: String,
        filename: String = "ProductFirmware.bin",
    ): ByteArray {
        val prefix = buildString {
            append("--").append(boundary).append("\r\n")
            append("Content-Disposition: form-data; name=\"CMD\"\r\n\r\n")
            append("SW_UPLOAD\r\n")
            append("--").append(boundary).append("\r\n")
            append("Content-Disposition: form-data; name=\"files\"; ")
            append("filename=\"").append(filename).append("\"\r\n")
            append("Content-Type: application/octet-stream\r\n\r\n")
        }.toByteArray(Charsets.US_ASCII)
        val suffix = "\r\n--$boundary--\r\n".toByteArray(Charsets.US_ASCII)
        return prefix + data + suffix
    }
}

class BaseToolsClient(
    private val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .writeTimeout(120, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .build(),
) {
    fun checkWebLogin(host: String, login: BaseWebLogin): WebLoginCheck {
        val request = Request.Builder()
            .url(BaseTools.webUrl(host))
            .header("User-Agent", BaseTools.USER_AGENT)
            .header(
                "Authorization",
                Credentials.basic(login.username, login.password),
            )
            .get()
            .build()
        return try {
            client.newCall(request).execute().use { response ->
                WebLoginCheck(
                    ok = response.isSuccessful,
                    statusCode = response.code,
                    message = if (response.isSuccessful) {
                        "Web login accepted"
                    } else {
                        "Web login rejected (HTTP ${response.code})"
                    },
                )
            }
        } catch (error: IOException) {
            WebLoginCheck(false, 0, error.message ?: "connection failed")
        }
    }

    fun queryWebLogin(
        host: String,
        port: Int = BaseTools.AT_PORT,
        timeoutMillis: Int = 2_000,
    ): String? {
        val address = InetAddress.getByName(
            BaseTools.normalizeHost(host).substringBefore(':'),
        )
        val socket = DatagramSocket()
        socket.soTimeout = timeoutMillis
        return try {
            val commands = listOf(
                "AT+WEBU\r".toByteArray(Charsets.US_ASCII),
                "AT+WEBU\r\n".toByteArray(Charsets.US_ASCII),
            )
            for (command in commands) {
                socket.send(
                    DatagramPacket(
                        command,
                        command.size,
                        address,
                        port,
                    ),
                )
                try {
                    val buffer = ByteArray(2048)
                    val response = DatagramPacket(buffer, buffer.size)
                    socket.receive(response)
                    return String(
                        response.data,
                        0,
                        response.length,
                        Charsets.UTF_8,
                    )
                } catch (_: SocketTimeoutException) {
                    // Try the other line ending.
                }
            }
            null
        } finally {
            socket.close()
        }
    }

    fun setWebLogin(
        host: String,
        login: BaseWebLogin,
        port: Int = BaseTools.AT_PORT,
    ): String? {
        val address = InetAddress.getByName(
            BaseTools.normalizeHost(host).substringBefore(':'),
        )
        val packet = BaseTools.atSet(login.username, login.password)
        val socket = DatagramSocket()
        socket.soTimeout = 2_000
        return try {
            socket.send(
                DatagramPacket(packet, packet.size, address, port),
            )
            val buffer = ByteArray(2048)
            val response = DatagramPacket(buffer, buffer.size)
            socket.receive(response)
            String(response.data, 0, response.length, Charsets.UTF_8)
        } catch (_: SocketTimeoutException) {
            null
        } catch (error: IOException) {
            throw IOException(error.message ?: "AT command failed", error)
        } finally {
            socket.close()
        }
    }

    fun openUdpSession(port: Int = BaseTools.AT_PORT): AtUdpSession {
        require(port in 1..65535) { "AT port is out of range" }
        val socket = DatagramSocket()
        socket.broadcast = true
        return AtUdpSession(socket, port)
    }

    /**
     * Discover the base MAC from the HF module's `HF-A11ASSISTHREAD` reply.
     * The binary join protocol needs the destination MAC.
     */
    fun discoverBase(
        host: String,
        port: Int = BaseTools.AT_PORT,
        timeoutMillis: Int = 1_500,
        attempts: Int = 2,
    ): BaseDiscovery? {
        val target = BaseTools.normalizeHost(host).substringBefore(':')
        val address = InetAddress.getByName(target)
        val payload = BaseTools.atPayload(
            "HF-A11ASSISTHREAD",
            AtTerminator.NONE,
        )
        repeat(attempts) {
            val socket = DatagramSocket()
            socket.soTimeout = timeoutMillis
            try {
                socket.send(DatagramPacket(payload, payload.size, address, port))
                while (true) {
                    val buffer = ByteArray(1024)
                    val packet = DatagramPacket(buffer, buffer.size)
                    try {
                        socket.receive(packet)
                    } catch (_: SocketTimeoutException) {
                        break
                    }
                    if (packet.address != address) continue
                    val text = String(
                        packet.data,
                        0,
                        packet.length,
                        Charsets.UTF_8,
                    )
                    val discovery = BaseTools.parseDiscovery(text)
                    if (discovery != null) return discovery
                }
            } finally {
                socket.close()
            }
        }
        return null
    }

    /** Ask the base MCU for visible 2.4 GHz networks (subcommand 5). */
    fun scanWifi(
        host: String,
        mac: ByteArray,
        timeoutMillis: Int = 6_000,
        sequence: Int = 1,
        port: Int = BaseTools.PROTOCOL_PORT,
    ): List<WifiNetwork> {
        val target = BaseTools.normalizeHost(host).substringBefore(':')
        val address = InetAddress.getByName(target)
        val packet = BaseTools.buildScanPacket(mac, sequence)
        val socket = DatagramSocket()
        socket.soTimeout = 500
        val networks = linkedMapOf<String, WifiNetwork>()
        val deadline = System.currentTimeMillis() + timeoutMillis
        try {
            socket.send(
                DatagramPacket(
                    packet,
                    packet.size,
                    address,
                    port,
                ),
            )
            while (System.currentTimeMillis() < deadline) {
                val buffer = ByteArray(2048)
                val response = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(response)
                } catch (_: SocketTimeoutException) {
                    if (networks.isNotEmpty()) break
                    continue
                }
                if (response.address != address) continue
                val data = response.data.copyOf(response.length)
                if (BaseTools.isAck(data, sequence)) break
                val network = BaseTools.parseScanResponse(data) ?: continue
                val previous = networks[network.ssid]
                if (previous == null || network.rssi > previous.rssi) {
                    networks[network.ssid] = network
                }
            }
        } finally {
            socket.close()
        }
        return networks.values.sortedByDescending { it.rssi }
    }

    /**
     * Send the MCU's binary Wi-Fi join (subcommand 3) and wait for the
     * 17-byte `0x80` acknowledgment. This is the local provisioning step the
     * AT commands cannot perform.
     */
    fun joinWifi(
        host: String,
        mac: ByteArray,
        ssid: String,
        password: String,
        security: Int = BaseTools.DEFAULT_SECURITY,
        encryption: Int = BaseTools.DEFAULT_ENCRYPTION,
        attempts: Int = 3,
        timeoutMillis: Int = 2_000,
        port: Int = BaseTools.PROTOCOL_PORT,
    ): WifiJoinResult {
        val target = BaseTools.normalizeHost(host).substringBefore(':')
        val address = InetAddress.getByName(target)
        repeat(attempts) { attempt ->
            val sequence = attempt + 1
            val packet = BaseTools.buildJoinPacket(
                mac = mac,
                ssid = ssid,
                password = password,
                security = security,
                encryption = encryption,
                sequence = sequence,
            )
            val socket = DatagramSocket()
            socket.soTimeout = timeoutMillis
            try {
                socket.send(
                    DatagramPacket(
                        packet,
                        packet.size,
                        address,
                        port,
                    ),
                )
                val deadline = System.currentTimeMillis() + timeoutMillis
                while (System.currentTimeMillis() < deadline) {
                    val buffer = ByteArray(1024)
                    val response = DatagramPacket(buffer, buffer.size)
                    try {
                        socket.receive(response)
                    } catch (_: SocketTimeoutException) {
                        break
                    }
                    if (response.address != address) continue
                    val data = response.data.copyOf(response.length)
                    if (BaseTools.isAck(data, sequence)) {
                        return WifiJoinResult(
                            ok = true,
                            ackHex = BaseTools.hex(data),
                            message = "Join ACK received (0x80)",
                        )
                    }
                }
            } finally {
                socket.close()
            }
        }
        return WifiJoinResult(
            ok = false,
            ackHex = null,
            message = "No join ACK after $attempts attempts. The base may " +
                "still have rebooted; reconnect to the home Wi-Fi and check " +
                "the router.",
        )
    }

    fun sendAtCommand(
        host: String,
        command: String,
        port: Int = BaseTools.AT_PORT,
        timeoutMillis: Int = 1_500,
        terminator: AtTerminator = AtTerminator.CR,
        transport: AtTransport = AtTransport.UDP,
        broadcast: Boolean = false,
    ): List<AtResponse> {
        require(command.isNotBlank()) { "AT command is empty" }
        require(port in 1..65535) { "AT port is out of range" }
        val payload = BaseTools.atPayload(command, terminator)
        return when (transport) {
            AtTransport.UDP -> sendUdp(
                host,
                payload,
                port,
                timeoutMillis,
                broadcast,
            )

            AtTransport.TCP -> sendTcp(host, payload, port, timeoutMillis)
        }
    }

    private fun sendUdp(
        host: String,
        payload: ByteArray,
        port: Int,
        timeoutMillis: Int,
        broadcast: Boolean,
    ): List<AtResponse> {
        val target = if (broadcast) {
            "255.255.255.255"
        } else {
            BaseTools.normalizeHost(host).substringBefore(':')
        }
        val address = InetAddress.getByName(target)
        val socket = DatagramSocket()
        socket.broadcast = true
        val results = mutableListOf<AtResponse>()
        val deadline = System.currentTimeMillis() + timeoutMillis
        try {
            socket.send(DatagramPacket(payload, payload.size, address, port))
            while (true) {
                val remaining = deadline - System.currentTimeMillis()
                if (remaining <= 0) break
                socket.soTimeout = remaining.toInt().coerceAtLeast(1)
                val buffer = ByteArray(2048)
                val packet = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(packet)
                } catch (_: SocketTimeoutException) {
                    break
                }
                val text = String(
                    packet.data,
                    0,
                    packet.length,
                    Charsets.UTF_8,
                ).trim()
                if (text.isNotEmpty()) {
                    results += AtResponse(
                        source = packet.address.hostAddress ?: "unknown",
                        text = text,
                    )
                }
                if (!broadcast && results.isNotEmpty()) break
            }
        } finally {
            socket.close()
        }
        return results
    }

    private fun sendTcp(
        host: String,
        payload: ByteArray,
        port: Int,
        timeoutMillis: Int,
    ): List<AtResponse> {
        val target = BaseTools.normalizeHost(host).substringBefore(':')
        val socket = Socket()
        try {
            socket.connect(InetSocketAddress(target, port), timeoutMillis)
            socket.soTimeout = timeoutMillis
            socket.getOutputStream().apply {
                write(payload)
                flush()
            }
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(2048)
            val deadline = System.currentTimeMillis() + timeoutMillis
            while (true) {
                val remaining = deadline - System.currentTimeMillis()
                if (remaining <= 0) break
                socket.soTimeout = remaining.toInt().coerceAtLeast(1)
                val read = try {
                    socket.getInputStream().read(buffer)
                } catch (_: SocketTimeoutException) {
                    break
                }
                if (read < 0) break
                output.write(buffer, 0, read)
            }
            val text = output.toString(Charsets.UTF_8.name()).trim()
            return if (text.isEmpty()) {
                emptyList()
            } else {
                listOf(AtResponse(source = target, text = text))
            }
        } finally {
            socket.close()
        }
    }

    fun downloadFirmware(
        url: String = BaseTools.FIRMWARE_URL,
    ): ByteArray {
        val request = Request.Builder()
            .url(url)
            .header("User-Agent", BaseTools.USER_AGENT)
            .get()
            .build()
        return client.newCall(request).execute().use { response ->
            if (!response.isSuccessful) {
                throw IOException("firmware download failed: HTTP ${response.code}")
            }
            val body = response.body ?: throw IOException("empty firmware response")
            val length = body.contentLength()
            if (length > BaseTools.MAX_FIRMWARE_BYTES) {
                throw IOException("firmware is too large ($length bytes)")
            }
            val data = body.bytes()
            if (data.size > BaseTools.MAX_FIRMWARE_BYTES) {
                throw IOException("firmware is too large (${data.size} bytes)")
            }
            data
        }
    }

    fun uploadFirmware(
        host: String,
        data: ByteArray,
        login: BaseWebLogin? = null,
    ): FirmwareUploadResult {
        require(data.size <= BaseTools.MAX_FIRMWARE_BYTES) {
            "firmware is too large (${data.size} bytes)"
        }
        val boundary = "----IntelSensorKit${System.currentTimeMillis()}"
        val body = BaseTools.multipartBody(data, boundary)
            .toRequestBody("multipart/form-data; boundary=$boundary".toMediaType())
        val builder = Request.Builder()
            .url(BaseTools.uploadUrl(host))
            .header("User-Agent", BaseTools.USER_AGENT)
            .header("Referer", BaseTools.webUrl(host))
            .post(body)
        if (login != null && login.username.isNotBlank()) {
            builder.header(
                "Authorization",
                Credentials.basic(login.username, login.password),
            )
        }
        return try {
            client.newCall(builder.build()).execute().use { response ->
                val text = response.body?.string().orEmpty()
                FirmwareUploadResult(
                    ok = text.contains("uccess"),
                    statusCode = response.code,
                    message = text.ifBlank {
                        if (response.isSuccessful) "Upload accepted" else response.message
                    }.take(500),
                    likelyReboot = false,
                )
            }
        } catch (error: IOException) {
            val message = error.message ?: "connection failed"
            val likelyReboot = listOf(
                "reset",
                "closed",
                "timeout",
                "unexpected end",
                "broken pipe",
            ).any { message.contains(it, ignoreCase = true) }
            FirmwareUploadResult(
                ok = false,
                statusCode = null,
                message = message,
                likelyReboot = likelyReboot,
            )
        }
    }
}
