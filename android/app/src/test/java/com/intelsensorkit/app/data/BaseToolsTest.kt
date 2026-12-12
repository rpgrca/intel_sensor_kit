package com.intelsensorkit.app.data

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class BaseToolsTest {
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

    private fun host(): String = "${server.hostName}:${server.port}"

    @Test
    fun normalizesHostAndBuildsUrls() {
        assertEquals("10.10.100.254", BaseTools.normalizeHost(" http://10.10.100.254/ "))
        assertEquals(
            "http://10.10.100.254/iweb.html",
            BaseTools.webUrl("10.10.100.254"),
        )
        assertEquals(
            "http://10.10.100.254/data_success.html",
            BaseTools.uploadUrl("http://10.10.100.254/"),
        )
    }

    @Test
    fun buildsAtCommands() {
        assertArrayEquals(
            "AT+WEBU\r".toByteArray(Charsets.US_ASCII),
            BaseTools.atQuery(),
        )
        assertArrayEquals(
            "AT+WEBU=admin,secret\r".toByteArray(Charsets.US_ASCII),
            BaseTools.atSet("admin", "secret"),
        )
    }

    @Test
    fun parsesAtWebuResponse() {
        assertEquals(
            BaseWebLogin("admin", "secret"),
            BaseTools.parseAtWebu("+ok=admin,secret\r\n"),
        )
        assertEquals(
            BaseWebLogin("admin", ""),
            BaseTools.parseAtWebu("+ok=admin,\r\n"),
        )
        assertNull(BaseTools.parseAtWebu("ERROR\r\n"))
        assertNull(BaseTools.parseAtWebu("+ok=admin\r\n"))
    }

    @Test
    fun buildsMultipartBody() {
        val data = byteArrayOf(1, 2, 3, 4)
        val body = BaseTools.multipartBody(data, "BOUNDARY")

        val text = body.toString(Charsets.ISO_8859_1)
        assertTrue(text.startsWith("--BOUNDARY\r\n"))
        assertTrue(text.contains("name=\"CMD\""))
        assertTrue(text.contains("SW_UPLOAD"))
        assertTrue(text.contains("name=\"files\""))
        assertTrue(text.contains("filename=\"ProductFirmware.bin\""))
        assertTrue(text.endsWith("\r\n--BOUNDARY--\r\n"))
        assertTrue(body.toList().windowed(4).any { it == data.toList() })
    }

    @Test
    fun buildsAtPayloadWithTerminator() {
        assertArrayEquals(
            "HF-A11ASSISTHREAD".toByteArray(Charsets.US_ASCII),
            BaseTools.atPayload("HF-A11ASSISTHREAD", AtTerminator.NONE),
        )
        assertArrayEquals(
            "AT+WEBU\r\n".toByteArray(Charsets.US_ASCII),
            BaseTools.atPayload("AT+WEBU", AtTerminator.CRLF),
        )
    }

    @Test
    fun sendsArbitraryAtCommandOverUdp() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        var request: String? = null
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            request = String(packet.data, 0, packet.length, Charsets.US_ASCII)
            val response = "HF-A11ASSISTHREAD,10.10.100.254,aabbccddeeff"
                .toByteArray(Charsets.US_ASCII)
            server.send(
                DatagramPacket(response, response.size, packet.address, packet.port),
            )
        }
        thread.start()
        try {
            val responses = BaseToolsClient().sendAtCommand(
                host = "127.0.0.1",
                command = "HF-A11ASSISTHREAD",
                port = server.localPort,
                timeoutMillis = 1_000,
                terminator = AtTerminator.NONE,
                transport = AtTransport.UDP,
            )
            assertEquals("HF-A11ASSISTHREAD", request)
            assertEquals(1, responses.size)
            assertEquals(
                "HF-A11ASSISTHREAD,10.10.100.254,aabbccddeeff",
                responses.single().text,
            )
        } finally {
            thread.join(3_000)
            server.close()
        }
    }

    @Test
    fun atSessionKeepsSourcePortForAck() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        var firstPort = -1
        var secondPort = -1
        val thread = Thread {
            val buffer = ByteArray(256)
            val first = DatagramPacket(buffer, buffer.size)
            server.receive(first)
            firstPort = first.port
            val reply = "10.10.100.254,AABBCCDDEEFF,HPA-4911"
                .toByteArray(Charsets.US_ASCII)
            server.send(
                DatagramPacket(reply, reply.size, first.address, first.port),
            )
            val second = DatagramPacket(buffer, buffer.size)
            server.receive(second)
            secondPort = second.port
            val ack = "+ok".toByteArray(Charsets.US_ASCII)
            server.send(
                DatagramPacket(ack, ack.size, second.address, second.port),
            )
        }
        thread.start()
        val session = BaseToolsClient().openUdpSession(server.localPort)
        try {
            val discovery = session.send(
                BaseTools.atPayload("HF-A11ASSISTHREAD", AtTerminator.NONE),
                timeoutMillis = 1_000,
                address = InetAddress.getByName("127.0.0.1"),
            )
            assertEquals(1, discovery.size)

            val ack = session.send(
                BaseTools.atPayload("+ok", AtTerminator.NONE),
                timeoutMillis = 1_000,
                address = InetAddress.getByName("127.0.0.1"),
            )
            assertEquals("+ok", ack.single().text)
            assertEquals(firstPort, secondPort)
        } finally {
            thread.join(3_000)
            session.close()
            server.close()
        }
    }

    @Test
    fun atSessionCollectsAllDatagrams() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            repeat(3) { index ->
                val reply = "line$index".toByteArray(Charsets.US_ASCII)
                server.send(
                    DatagramPacket(
                        reply,
                        reply.size,
                        packet.address,
                        packet.port,
                    ),
                )
            }
        }
        thread.start()
        val session = BaseToolsClient().openUdpSession(server.localPort)
        try {
            val responses = session.send(
                "AT+H\r".toByteArray(Charsets.US_ASCII),
                timeoutMillis = 500,
                address = InetAddress.getByName("127.0.0.1"),
                collectAll = true,
            )

            assertEquals(3, responses.size)
            assertEquals(
                listOf("line0", "line1", "line2"),
                responses.map { it.text },
            )
        } finally {
            thread.join(3_000)
            session.close()
            server.close()
        }
    }

    @Test
    fun retrievesWebLoginOverUdp() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        var request: String? = null
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            request = String(packet.data, 0, packet.length, Charsets.US_ASCII)
            val response = "+ok=admin,secret\r\n".toByteArray(Charsets.US_ASCII)
            server.send(
                DatagramPacket(response, response.size, packet.address, packet.port),
            )
        }
        thread.start()
        try {
            val raw = BaseToolsClient().queryWebLogin(
                "127.0.0.1",
                port = server.localPort,
            )
            assertEquals("+ok=admin,secret\r\n", raw)
            assertEquals("AT+WEBU\r", request)
        } finally {
            thread.join(3_000)
            server.close()
        }
    }

    @Test
    fun setsWebLoginOverUdp() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        var request: String? = null
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            request = String(packet.data, 0, packet.length, Charsets.US_ASCII)
            val response = "+ok=admin,secret\r\n".toByteArray(Charsets.US_ASCII)
            server.send(
                DatagramPacket(response, response.size, packet.address, packet.port),
            )
        }
        thread.start()
        try {
            val raw = BaseToolsClient().setWebLogin(
                "127.0.0.1",
                BaseWebLogin("admin", "secret"),
                port = server.localPort,
            )
            assertEquals("+ok=admin,secret\r\n", raw)
            assertEquals("AT+WEBU=admin,secret\r", request)
        } finally {
            thread.join(3_000)
            server.close()
        }
    }

    @Test
    fun checksWebLoginWithBasicAuth() {
        server.enqueue(MockResponse().setResponseCode(200).setBody("ok"))

        val result = BaseToolsClient().checkWebLogin(
            host(),
            BaseWebLogin("admin", "secret"),
        )

        assertTrue(result.ok)
        val request = server.takeRequest()
        assertEquals("/iweb.html", request.path)
        assertTrue(
            request.getHeader("Authorization")!!.startsWith("Basic "),
        )
    }

    @Test
    fun uploadsFirmwareAsMultipart() {
        server.enqueue(MockResponse().setResponseCode(200).setBody("success"))

        val result = BaseToolsClient().uploadFirmware(
            host(),
            byteArrayOf(9, 8, 7),
            BaseWebLogin("admin", "secret"),
        )

        assertTrue(result.ok)
        val request = server.takeRequest()
        assertEquals("/data_success.html", request.path)
        assertEquals("POST", request.method)
        val body = request.body.readUtf8()
        assertTrue(body.contains("name=\"CMD\""))
        assertTrue(body.contains("SW_UPLOAD"))
        assertTrue(body.contains("name=\"files\""))
        assertTrue(body.contains("ProductFirmware.bin"))
    }
}
