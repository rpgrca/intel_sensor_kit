package com.intelsensorkit.app.data

import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class WifiProvisioningTest {
    private val mac = BaseTools.parseMac("AA:BB:CC:DD:EE:FF")

    @Test
    fun buildsJoinPacket() {
        val packet = BaseTools.buildJoinPacket(
            mac = mac,
            ssid = "TestWiFi",
            password = "secret123",
            security = 3,
            encryption = 4,
            sequence = 7,
        )

        assertEquals(86, packet.size)
        assertEquals(0, packet[0].toInt())
        assertArrayEquals(mac, packet.copyOfRange(7, 13))
        assertEquals(7, packet[13].toInt())
        assertEquals(0, packet[14].toInt())
        assertEquals(0, packet[15].toInt())
        assertEquals(161, packet[16].toInt() and 0xFF)
        assertEquals(3, packet[17].toInt())
        assertEquals("TestWiFi", String(packet, 18, 8, Charsets.UTF_8))
        assertEquals(0, packet[26].toInt())
        assertEquals(3, packet[51].toInt())
        assertEquals(4, packet[52].toInt())
        assertEquals("secret123", String(packet, 53, 9, Charsets.UTF_8))
        assertEquals(0, packet[62].toInt())
    }

    @Test
    fun buildsScanPacket() {
        val packet = BaseTools.buildScanPacket(mac, sequence = 2)

        assertEquals(18, packet.size)
        assertEquals(2, packet[13].toInt())
        assertEquals(161, packet[16].toInt() and 0xFF)
        assertEquals(5, packet[17].toInt())
    }

    @Test
    fun parsesDiscoveryReply() {
        val discovery = BaseTools.parseDiscovery(
            "10.10.100.254,AABBCCDDEEFF,HPA-4911",
        )

        assertEquals("10.10.100.254", discovery?.ip)
        assertEquals("AA:BB:CC:DD:EE:FF", discovery?.mac)
        assertEquals("HPA-4911", discovery?.model)
        assertNull(BaseTools.parseDiscovery("no mac here"))
    }

    @Test
    fun parsesScanResponse() {
        val data = ByteArray(54)
        data[16] = 161.toByte()
        data[17] = 6.toByte()
        "TestWiFi".toByteArray().copyInto(data, 18)
        data[51] = 3
        data[52] = 4
        data[53] = 72

        val network = BaseTools.parseScanResponse(data)

        assertEquals("TestWiFi", network?.ssid)
        assertEquals(3, network?.security)
        assertEquals(4, network?.encryption)
        assertEquals(72, network?.rssi)
        assertNull(BaseTools.parseScanResponse(ByteArray(10)))
    }

    @Test
    fun recognizesAck() {
        val ack = ByteArray(17)
        ack[13] = 1
        ack[16] = 0x80.toByte()

        assertTrue(BaseTools.isAck(ack, 1))
        assertFalse(BaseTools.isAck(ack, 2))
        assertFalse(BaseTools.isAck(ByteArray(16)))
        assertFalse(BaseTools.isAck(ByteArray(17), 1))
    }

    @Test
    fun joinWifiSendsPacketAndAcceptsAck() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        var received: ByteArray? = null
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            received = packet.data.copyOf(packet.length)
            val ack = ByteArray(17)
            ack[13] = packet.data[13]
            ack[16] = 0x80.toByte()
            server.send(
                DatagramPacket(
                    ack,
                    ack.size,
                    packet.address,
                    packet.port,
                ),
            )
        }
        thread.start()
        try {
            val result = BaseToolsClient().joinWifi(
                host = "127.0.0.1",
                mac = mac,
                ssid = "TestWiFi",
                password = "secret123",
                attempts = 1,
                timeoutMillis = 1_000,
                port = server.localPort,
            )

            assertTrue(result.ok)
            assertEquals(86, received?.size)
            assertEquals(3, received?.get(17)?.toInt())
            assertEquals(
                "TestWiFi",
                String(received!!, 18, 8, Charsets.UTF_8),
            )
        } finally {
            thread.join(3_000)
            server.close()
        }
    }

    @Test
    fun scanWifiParsesResponses() {
        val server = DatagramSocket(0, InetAddress.getByName("127.0.0.1"))
        server.soTimeout = 3_000
        val thread = Thread {
            val buffer = ByteArray(256)
            val packet = DatagramPacket(buffer, buffer.size)
            server.receive(packet)
            val sequence = packet.data[13]

            fun response(ssid: String, rssi: Int): ByteArray {
                val data = ByteArray(54)
                data[16] = 161.toByte()
                data[17] = 6.toByte()
                ssid.toByteArray().copyInto(data, 18)
                data[51] = 3
                data[52] = 4
                data[53] = rssi.toByte()
                return data
            }

            val first = response("TestWiFi", 72)
            server.send(
                DatagramPacket(
                    first,
                    first.size,
                    packet.address,
                    packet.port,
                ),
            )
            val second = response("other", 30)
            server.send(
                DatagramPacket(
                    second,
                    second.size,
                    packet.address,
                    packet.port,
                ),
            )
            val ack = ByteArray(17)
            ack[13] = sequence
            ack[16] = 0x80.toByte()
            server.send(
                DatagramPacket(
                    ack,
                    ack.size,
                    packet.address,
                    packet.port,
                ),
            )
        }
        thread.start()
        try {
            val networks = BaseToolsClient().scanWifi(
                host = "127.0.0.1",
                mac = mac,
                timeoutMillis = 1_000,
                port = server.localPort,
            )

            assertEquals(
                listOf("TestWiFi", "other"),
                networks.map { it.ssid },
            )
            assertEquals(72, networks.first().rssi)
        } finally {
            thread.join(3_000)
            server.close()
        }
    }
}
