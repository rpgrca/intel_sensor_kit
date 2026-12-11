package com.intelsensorkit.app.data

import java.net.URI
import java.net.URISyntaxException
import java.net.URLEncoder

/** Normalizes daemon base URLs and builds browser report links. */
object ServerUrl {
    fun normalize(raw: String): String {
        var value = raw.trim()
        require(value.isNotEmpty()) { "server URL is required" }

        val schemeEnd = value.indexOf("://")
        if (schemeEnd >= 0) {
            val scheme = value.substring(0, schemeEnd).lowercase()
            require(scheme == "http" || scheme == "https") {
                "server URL must use http or https"
            }
        } else {
            value = "http://$value"
        }
        value = value.trimEnd('/')

        val uri = try {
            URI(value)
        } catch (error: URISyntaxException) {
            throw IllegalArgumentException(
                "invalid server URL: ${error.reason}",
                error,
            )
        }
        require(uri.scheme == "http" || uri.scheme == "https") {
            "server URL must use http or https"
        }
        require(!uri.host.isNullOrBlank()) { "server URL needs a host" }
        return value
    }

    fun reportUrl(
        baseUrl: String,
        kitName: String,
        token: String,
        from: Long? = null,
        to: Long? = null,
    ): String {
        val builder = StringBuilder(normalize(baseUrl))
            .append("/kits/")
            .append(encodeSegment(kitName))
            .append("/report")

        val params = buildList {
            if (token.isNotBlank()) add("token" to token)
            if (from != null) add("from" to from.toString())
            if (to != null) add("to" to to.toString())
        }
        if (params.isNotEmpty()) {
            builder.append('?')
            builder.append(
                params.joinToString("&") { (key, value) ->
                    "$key=${encodeQuery(value)}"
                },
            )
        }
        return builder.toString()
    }

    private fun encodeSegment(value: String): String =
        URLEncoder.encode(value, "UTF-8").replace("+", "%20")

    private fun encodeQuery(value: String): String =
        URLEncoder.encode(value, "UTF-8").replace("+", "%20")
}
