package com.intelsensorkit.app.data

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class ApiClientTest {
    private lateinit var server: MockWebServer

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun client(token: String = "secret"): ApiClient = ApiClient(
        baseUrl = { server.url("/").toString().trimEnd('/') },
        token = { token },
    )

    private fun json(body: String): MockResponse =
        MockResponse()
            .setHeader("Content-Type", "application/json")
            .setBody(body)

    @Test
    fun fetchKitsSendsBearerToken() {
        server.enqueue(
            json(
                """{"kits":[{"name":"office","online":true,
                   "status":{"mode":"cool","measured_temperature":24.3,
                   "target_temperature":24.0}}]}""",
            ),
        )

        val kits = client().fetchKits()

        assertEquals(1, kits.size)
        assertEquals("office", kits.single().name)
        assertEquals(24.3, kits.single().status!!.measuredTemperature, 0.001)

        val request = server.takeRequest()
        assertEquals("GET", request.method)
        assertEquals("/kits", request.path)
        assertEquals("Bearer secret", request.getHeader("Authorization"))
    }

    @Test
    fun omitsAuthorizationWhenTokenIsBlank() {
        server.enqueue(json("""{"kits":[]}"""))

        assertTrue(client(token = "  ").fetchKits().isEmpty())

        val request = server.takeRequest()
        assertNull(request.getHeader("Authorization"))
    }

    @Test
    fun turnOnPostsToTheActionPath() {
        server.enqueue(json("""{"ok":true}"""))

        client().turnOn("office")

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/kits/office/on", request.path)
    }

    @Test
    fun resyncPostsToTheResyncPath() {
        server.enqueue(json("""{"ok":true,"subscribe":true,"enumerate":true,"poll":true}"""))

        client().resync("office")

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/kits/office/resync", request.path)
    }

    @Test
    fun setTemperatureSendsJsonBody() {
        server.enqueue(json("""{"ok":true}"""))

        client().setTemperature("office", 24.5)

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/kits/office/temperature", request.path)
        assertTrue(request.body.readUtf8().contains("\"temperature\":24.5"))
    }

    @Test
    fun setModeAndFanSendJsonBodies() {
        server.enqueue(json("""{"ok":true}"""))
        server.enqueue(json("""{"ok":true}"""))

        client().setMode("office", "heat")
        client().setFan("office", "high")

        val modeRequest = server.takeRequest()
        assertEquals("/kits/office/mode", modeRequest.path)
        assertTrue(modeRequest.body.readUtf8().contains("\"mode\":\"heat\""))

        val fanRequest = server.takeRequest()
        assertEquals("/kits/office/fan", fanRequest.path)
        assertTrue(fanRequest.body.readUtf8().contains("\"fan\":\"high\""))
    }

    @Test
    fun fetchHistoryUsesLimit() {
        server.enqueue(
            json(
                """{"history":[{"timestamp":1.0,"kit":"office","online":true,
                   "mode":"cool","measured_temperature":24.3,
                   "target_temperature":24.0}]}""",
            ),
        )

        val rows = client().fetchHistory("office", limit = 50)

        assertEquals(1, rows.size)
        assertEquals("office", rows.single().kit)
        assertEquals("/kits/office/history?limit=50", server.takeRequest().path)
    }

    @Test
    fun throwsApiExceptionOnErrorStatus() {
        server.enqueue(
            MockResponse()
                .setResponseCode(401)
                .setBody("unauthorized"),
        )

        val error = assertThrows(ApiException::class.java) {
            client().fetchKits()
        }

        assertEquals(401, error.statusCode)
        assertEquals("unauthorized", error.message)
    }

    @Test
    fun encodesKitNameInPath() {
        server.enqueue(json("""{"ok":true}"""))

        client().turnOn("living room")

        val request = server.takeRequest()
        assertTrue(request.path!!.startsWith("/kits/living%20room/on"))
    }

    @Test
    fun fetchKitParsesSingleState() {
        server.enqueue(
            json(
                """{"name":"office","online":false,"status":null,"ir":null}""",
            ),
        )

        val kit = client().fetchKit("office")

        assertFalse(kit.online)
        assertNull(kit.status)
        assertEquals("/kits/office", server.takeRequest().path)
    }
}
