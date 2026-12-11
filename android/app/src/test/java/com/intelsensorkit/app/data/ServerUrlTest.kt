package com.intelsensorkit.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class ServerUrlTest {
    @Test
    fun addsSchemeAndTrimsWhitespaceAndSlash() {
        assertEquals(
            "http://192.168.1.50:8787",
            ServerUrl.normalize("  192.168.1.50:8787/ "),
        )
    }

    @Test
    fun keepsHttpsAndStripsTrailingSlashes() {
        assertEquals(
            "https://kit.example.com",
            ServerUrl.normalize("https://kit.example.com//"),
        )
    }

    @Test
    fun acceptsHttpWithPathPrefix() {
        assertEquals(
            "http://10.0.2.2:8787",
            ServerUrl.normalize("http://10.0.2.2:8787/"),
        )
    }

    @Test
    fun rejectsBlankAndUnsupportedUrls() {
        assertThrows(IllegalArgumentException::class.java) {
            ServerUrl.normalize("   ")
        }
        assertThrows(IllegalArgumentException::class.java) {
            ServerUrl.normalize("ftp://kit.local")
        }
        assertThrows(IllegalArgumentException::class.java) {
            ServerUrl.normalize("http://")
        }
    }

    @Test
    fun buildsReportUrlWithEncodedTokenAndRange() {
        val url = ServerUrl.reportUrl(
            baseUrl = "http://192.168.1.50:8787/",
            kitName = "living room",
            token = "a b&c",
            from = 0,
            to = 60,
        )

        assertEquals(
            "http://192.168.1.50:8787/kits/living%20room/report" +
                "?token=a%20b%26c&from=0&to=60",
            url,
        )
    }

    @Test
    fun buildsReportUrlWithoutTokenOrRange() {
        val url = ServerUrl.reportUrl(
            baseUrl = "http://10.0.2.2:8787",
            kitName = "office",
            token = "",
        )

        assertEquals("http://10.0.2.2:8787/kits/office/report", url)
    }
}
