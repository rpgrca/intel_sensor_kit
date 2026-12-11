package com.intelsensorkit.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class KitJsonTest {
    private val kitJson = """
        {
          "name": "office",
          "host": "192.168.1.50",
          "mac": "ac:cf:23:77:fb:fe",
          "model": "HPA-4911",
          "firmware": "1.0.0.17",
          "online": true,
          "last_seen": 123.4,
          "last_subscribe": 120.0,
          "last_poll": 121.0,
          "failures": 0,
          "last_error": null,
          "status": {
            "mode": "cool",
            "mode_raw": 2,
            "fan": "medium",
            "fan_raw": 1,
            "flags": 16,
            "is_on": true,
            "measured_temperature": 24.3,
            "target_temperature": 24.0,
            "timer_on_minutes": 0,
            "timer_off_minutes": 0
          },
          "ir": {
            "rssi": 71,
            "battery": 3723,
            "ir_mac": "fe:46:10:3e:8b:aa"
          }
        }
    """.trimIndent()

    @Test
    fun parsesKitWithStatusAndIr() {
        val kit = KitJson.parseKit(kitJson)

        assertEquals("office", kit.name)
        assertEquals("192.168.1.50", kit.host)
        assertEquals("ac:cf:23:77:fb:fe", kit.mac)
        assertEquals("HPA-4911", kit.model)
        assertEquals("1.0.0.17", kit.firmware)
        assertTrue(kit.online)
        assertEquals(123.4, kit.lastSeen!!, 0.0001)
        assertNull(kit.lastError)

        val status = kit.status!!
        assertEquals("cool", status.mode)
        assertEquals(2, status.modeRaw)
        assertEquals("medium", status.fan)
        assertTrue(status.isOn)
        assertEquals(24.3, status.measuredTemperature, 0.0001)
        assertEquals(24.0, status.targetTemperature, 0.0001)

        val ir = kit.ir!!
        assertEquals(71, ir.rssi)
        assertEquals(3723, ir.battery)
        assertEquals("fe:46:10:3e:8b:aa", ir.irMac)
    }

    @Test
    fun parsesKitWithoutOptionalSections() {
        val kit = KitJson.parseKit(
            """{"name":"bedroom","online":false,"last_error":"timeout"}""",
        )

        assertEquals("bedroom", kit.name)
        assertFalse(kit.online)
        assertEquals("timeout", kit.lastError)
        assertNull(kit.model)
        assertNull(kit.firmware)
        assertNull(kit.lastSeen)
        assertNull(kit.status)
        assertNull(kit.ir)
    }

    @Test
    fun parsesSnapshotList() {
        val kits = KitJson.parseKits(
            """{"kits":[$kitJson,{"name":"kitchen","online":true}]}""",
        )

        assertEquals(2, kits.size)
        assertEquals("office", kits[0].name)
        assertEquals("kitchen", kits[1].name)
    }

    @Test
    fun parsesIrPresenceAndLowBattery() {
        val kit = KitJson.parseKit(
            """
            {"name":"office","online":true,"ir":{
              "rssi":129,
              "battery":0,
              "ir_mac":"fe:46:10:3e:8b:aa",
              "present":false,
              "low_battery":false,
              "age_seconds":12.5
            }}
            """.trimIndent(),
        )

        val ir = kit.ir!!
        assertFalse(ir.present)
        assertFalse(ir.lowBattery)
        assertEquals(12.5, ir.ageSeconds!!, 0.001)
    }

    @Test
    fun parsesIrLowBattery() {
        val kit = KitJson.parseKit(
            """
            {"name":"office","online":true,"ir":{
              "rssi":60,
              "battery":3400,
              "ir_mac":"fe:46:10:3e:8b:aa",
              "present":true,
              "low_battery":true,
              "age_seconds":null
            }}
            """.trimIndent(),
        )

        val ir = kit.ir!!
        assertTrue(ir.present)
        assertTrue(ir.lowBattery)
        assertNull(ir.ageSeconds)
    }

    @Test
    fun parsesHistoryRows() {
        val rows = KitJson.parseHistory(
            """
            {"history":[{
              "timestamp": 1700000000.5,
              "kit": "office",
              "online": true,
              "mode": "heat",
              "mode_raw": 3,
              "fan": "high",
              "fan_raw": 2,
              "flags": 0,
              "measured_temperature": 19.5,
              "target_temperature": 21.0,
              "timer_on_minutes": 0,
              "timer_off_minutes": 30
            }]}
            """.trimIndent(),
        )

        assertEquals(1, rows.size)
        val row = rows.single()
        assertEquals(1700000000.5, row.timestamp, 0.001)
        assertEquals("office", row.kit)
        assertEquals("heat", row.mode)
        assertEquals(3, row.modeRaw)
        assertEquals("high", row.fan)
        assertEquals(19.5, row.measuredTemperature, 0.001)
        assertEquals(21.0, row.targetTemperature, 0.001)
        assertEquals(30, row.timerOffMinutes)
    }
}
