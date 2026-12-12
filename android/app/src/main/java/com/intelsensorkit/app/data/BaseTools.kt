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
