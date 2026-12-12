package com.intelsensorkit.app.data

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject

class ApiException(val statusCode: Int, message: String) : Exception(message)

/**
 * Blocking client for the daemon REST API.
 *
 * The base URL and token are read from providers so a settings change takes
 * effect without rebuilding the client. Call from a background thread.
 */
class ApiClient(
    private val client: OkHttpClient = OkHttpClient(),
    private val baseUrl: () -> String,
    private val token: () -> String,
) {
    fun fetchKits(): List<Kit> =
        execute(get("/kits")).let(KitJson::parseKits)

    fun fetchKit(name: String): Kit =
        execute(get("/kits/${encodeSegment(name)}")).let(KitJson::parseKit)

    fun fetchHistory(name: String, limit: Int = 200): List<HistoryEntry> {
        require(limit >= 1) { "limit must be positive" }
        return execute(
            get("/kits/${encodeSegment(name)}/history?limit=$limit"),
        ).let(KitJson::parseHistory)
    }

    fun turnOn(name: String) =
        command(name, "on")

    fun turnOff(name: String) =
        command(name, "off")

    fun setMode(name: String, mode: String) =
        command(name, "mode", JSONObject().put("mode", mode))

    fun setFan(name: String, fan: String) =
        command(name, "fan", JSONObject().put("fan", fan))

    fun setTemperature(name: String, temperature: Double) =
        command(name, "temperature", JSONObject().put("temperature", temperature))

    fun resync(name: String) =
        command(name, "resync")

    fun command(name: String, action: String, payload: JSONObject? = null) {
        val path = "/kits/${encodeSegment(name)}/$action"
        execute(post(path, payload?.toString()))
    }

    private fun get(path: String): Request =
        requestBuilder(path).get().build()

    private fun post(path: String, json: String?): Request {
        val body: RequestBody = (json ?: "{}")
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        return requestBuilder(path).post(body).build()
    }

    private fun requestBuilder(path: String): Request.Builder {
        val url = ServerUrl.normalize(baseUrl()) + path
        val builder = Request.Builder().url(url)
        val value = token()
        if (value.isNotBlank()) {
            builder.header("Authorization", "Bearer $value")
        }
        return builder
    }

    private fun execute(request: Request): String {
        client.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                val message = body.ifBlank { response.message }
                throw ApiException(response.code, message)
            }
            return body
        }
    }

    private fun encodeSegment(value: String): String =
        java.net.URLEncoder.encode(value, "UTF-8").replace("+", "%20")
}
