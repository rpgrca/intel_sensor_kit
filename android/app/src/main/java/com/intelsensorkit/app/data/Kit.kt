package com.intelsensorkit.app.data

import org.json.JSONObject

/** Current status reported by a kit. */
data class KitStatus(
    val mode: String,
    val modeRaw: Int,
    val fan: String,
    val fanRaw: Int,
    val flags: Int,
    val isOn: Boolean,
    val measuredTemperature: Double,
    val targetTemperature: Double,
    val timerOnMinutes: Int,
    val timerOffMinutes: Int,
)

/** Optional infrared-unit diagnostics. */
data class IrStatus(
    val rssi: Int,
    val battery: Int,
    val irMac: String,
    val present: Boolean,
    val lowBattery: Boolean,
    val ageSeconds: Double?,
)

/** One kit as returned by `GET /kits`. */
data class Kit(
    val name: String,
    val host: String,
    val mac: String,
    val model: String?,
    val firmware: String?,
    val online: Boolean,
    val lastSeen: Double?,
    val lastError: String?,
    val status: KitStatus?,
    val ir: IrStatus?,
)

/** One row from `GET /kits/{name}/history`. */
data class HistoryEntry(
    val timestamp: Double,
    val kit: String,
    val online: Boolean,
    val mode: String,
    val modeRaw: Int,
    val fan: String,
    val fanRaw: Int,
    val flags: Int,
    val measuredTemperature: Double,
    val targetTemperature: Double,
    val timerOnMinutes: Int,
    val timerOffMinutes: Int,
)

/** JSON parsing for the daemon API. Kept independent of Android classes. */
object KitJson {
    fun parseKits(text: String): List<Kit> {
        val array = JSONObject(text).getJSONArray("kits")
        return buildList(array.length()) {
            for (index in 0 until array.length()) {
                add(parseKit(array.getJSONObject(index)))
            }
        }
    }

    fun parseKit(text: String): Kit = parseKit(JSONObject(text))

    fun parseKit(obj: JSONObject): Kit = Kit(
        name = obj.getString("name"),
        host = obj.optString("host", ""),
        mac = obj.optString("mac", ""),
        model = obj.stringOrNull("model"),
        firmware = obj.stringOrNull("firmware"),
        online = obj.optBoolean("online", false),
        lastSeen = obj.numberOrNull("last_seen"),
        lastError = obj.stringOrNull("last_error"),
        status = obj.optJSONObject("status")?.let(::parseStatus),
        ir = obj.optJSONObject("ir")?.let(::parseIr),
    )

    fun parseHistory(text: String): List<HistoryEntry> {
        val array = JSONObject(text).getJSONArray("history")
        return buildList(array.length()) {
            for (index in 0 until array.length()) {
                add(parseHistoryEntry(array.getJSONObject(index)))
            }
        }
    }

    private fun parseStatus(obj: JSONObject): KitStatus = KitStatus(
        mode = obj.optString("mode", "off"),
        modeRaw = obj.optInt("mode_raw", 0),
        fan = obj.optString("fan", "auto"),
        fanRaw = obj.optInt("fan_raw", 0),
        flags = obj.optInt("flags", 0),
        isOn = obj.optBoolean("is_on", false),
        measuredTemperature = obj.optDouble("measured_temperature", 0.0),
        targetTemperature = obj.optDouble("target_temperature", 0.0),
        timerOnMinutes = obj.optInt("timer_on_minutes", 0),
        timerOffMinutes = obj.optInt("timer_off_minutes", 0),
    )

    private fun parseIr(obj: JSONObject): IrStatus = IrStatus(
        rssi = obj.optInt("rssi", 0),
        battery = obj.optInt("battery", 0),
        irMac = obj.optString("ir_mac", ""),
        present = if (obj.has("present")) {
            obj.optBoolean("present")
        } else {
            obj.optInt("battery", 0) > 0
        },
        lowBattery = obj.optBoolean("low_battery", false),
        ageSeconds = if (obj.isNull("age_seconds")) {
            null
        } else {
            obj.optDouble("age_seconds")
        },
    )

    private fun parseHistoryEntry(obj: JSONObject): HistoryEntry = HistoryEntry(
        timestamp = obj.optDouble("timestamp", 0.0),
        kit = obj.optString("kit", ""),
        online = obj.optBoolean("online", false),
        mode = obj.optString("mode", "off"),
        modeRaw = obj.optInt("mode_raw", 0),
        fan = obj.optString("fan", "auto"),
        fanRaw = obj.optInt("fan_raw", 0),
        flags = obj.optInt("flags", 0),
        measuredTemperature = obj.optDouble("measured_temperature", 0.0),
        targetTemperature = obj.optDouble("target_temperature", 0.0),
        timerOnMinutes = obj.optInt("timer_on_minutes", 0),
        timerOffMinutes = obj.optInt("timer_off_minutes", 0),
    )

    private fun JSONObject.stringOrNull(key: String): String? =
        if (isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }

    private fun JSONObject.numberOrNull(key: String): Double? =
        if (isNull(key)) null else optDouble(key)
}
