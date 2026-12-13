# HPA-4911 local UDP protocol

This document describes the local protocol used by the BGH Smart Control Kit
(HPA-4911) WiFi base. It was reconstructed from the community `bgh_smart`
project (MIT) and interoperability analysis of the official Android app.

The protocol is implemented by the **WiFi base**. The battery-powered IR unit
is transparent to the network: the base talks to it over BLE and sends IR to the
air conditioner.

> The protocol has no authentication. Keep it on a trusted LAN and never expose
> the UDP ports to the internet.

## Transport

| Item | Value |
|---|---|
| Commands to the kit | UDP to `<kit-ip>:20910` |
| Status / debug from the kit | UDP to `255.255.255.255:20911` |
| Typical kit MAC prefix | `ac:cf:23` |
| Header size | 17 bytes |
| Byte order | Little-endian where multi-byte values are used |

A client normally binds UDP `20911`, subscribes to the kit, and sends commands
to `20910`. Replies to a command are unicast back to the source port. Status
broadcasts are sent to the broadcast address on `20911`.

Global broadcast discovery is not reliable on every network. Unicast
enumeration to a known kit address works and is the recommended discovery path
(for example, after an ARP scan).

## Header

| Offset | Size | Field |
|---|---|---|
| 0 | 1 | Protocol version (`0x00`) |
| 1 | 6 | Source MAC. The app uses `00:00:00:00:00:00`; the kit uses its own MAC in broadcasts. |
| 7 | 6 | Destination MAC. Use the kit MAC for unicast; `ff:ff:ff:ff:ff:ff` for broadcasts. |
| 13 | 1 | Sequence number. The kit echoes it in replies. |
| 14 | 1 | Source endpoint (`0` = device, `1` = thermostat/AC) |
| 15 | 1 | Destination endpoint (`0` = device, `1` = thermostat/AC) |
| 16 | 1 | Command ID |

## Commands

| Command | Value | Payload |
|---|---|---|
| ACK | 128 | none |
| NAK | 129 | none |
| Debug (text broadcast) | 245 | ASCII text |
| Status report | 253 | status type + values |
| Ping | 224 | `01 41` |
| Ping reply | 240 | `01 41` |
| Poll | 228 | none; destination endpoint `1` |
| Join / enumeration / subscribe | 161 | subcommand + optional data |
| HVAC SetMode | 97 | `mode, fan, flags, temp_lo, temp_hi` |
| HVAC command | 98 | one command byte (used by some models for swing/turbo) |
| Custom command | 162 | subcommand + parameters |
| Leave | 175 | none |
| Reboot | 164 | none |

### Join subcommands

| Subcommand | Value | Meaning |
|---|---|---|
| Enumerate | 1 | Enumerate a device |
| Enumerate response | 2 | Response with model/firmware text |
| WiFi join | 3 | Send WiFi credentials |
| Enumerate all | 4 | Broadcast/unicast discovery |
| Scan | 5 | Scan WiFi networks |
| Scan response | 6 | WiFi scan results |
| Subscribe | 12 | Subscribe to status broadcasts |
| Unsubscribe | 13 | Unsubscribe |

The enumeration response payload is ASCII:

```text
HPA-4911,1.0.0.17,HPA-4911-BLE,1.0.0.4,HPA-4910,1.0.0.7,HPA-4910-BIOS,1.5
```

Treat it as `model,firmware,...`; the first two comma-separated fields are the
base model and firmware version.

## Status report (`cmd 253`)

A status report is 29 bytes for HVAC status:

| Offset | Size | Field |
|---|---|---|
| 17 | 1 | Status type (`6` = HVAC) |
| 18 | 1 | Mode |
| 19 | 1 | Fan |
| 20 | 1 | Flags |
| 21 | 2 | Measured temperature, signed int16 little-endian, value / 100 |
| 23 | 2 | Target temperature, signed int16 little-endian, value / 100 |
| 25 | 2 | Timer-on minutes (unsigned) |
| 27 | 2 | Timer-off minutes (unsigned) |

Other observed status types: `1` = light, `4` = curtain, `7` = door lock,
`8` = IAS sensor. Types `2`, `3`, and `5` appear in the app but are not decoded.

### Modes

| Value | Mode |
|---|---|
| 0 | Off |
| 1 | Cool |
| 2 | Heat |
| 3 | Dry |
| 4 | Fan only |
| 254 | Auto |

`253` appears in the app as a "last mode" quick-toggle value.

### Fan

| Value | Speed |
|---|---|
| 1 | Low |
| 2 | Medium |
| 3 | High |
| 255 | Auto / not applicable |

### Flags

| Bit | Meaning |
|---|---|
| `0x08` | Turbo |
| `0x10` | Horizontal swing |
| `0x20` | Vertical swing |

Some models use command `98` for swing/turbo instead of the SetMode flags. The
HPA-4911 flow observed here uses the flags.

## SetMode (`cmd 97`)

Payload, 5 bytes:

```text
mode, fan, flags, temp_lo, temp_hi
```

Temperature is `round(temperature_c * 100)` as a signed 16-bit little-endian
value. For example, 24.00 °C is `0x0960`, sent as `60 09`.

The destination endpoint is `1`.

## Custom commands (`cmd 162`)

| Subcommand | Payload | Meaning |
|---|---|---|
| 88 | `[codec, sensor]` | Store IR codec and state sensor |
| 90 | `[1]` / `[0]` | Enter / leave IR learning mode |
| 92 | `[30]` | Query IR unit status |
| 95 | `[codec]` | Kit → app: codec detected from a remote |
| 100 | none | Calibrate vibration zero and store configuration |
| 101 | `[offset_lo, offset_hi]` | Ambient temperature offset, int16 LE ×100 |

### Sensor values for subcommand 88

| Value | Sensor |
|---|---|
| 0 | None |
| 1 | Consumption sensor at the base outlet |
| 2 | Vibration sensor in the IR unit |
| 3 | Other / unused |

For a **non-toggle** codec, use sensor `0`; the AC uses discrete on/off frames,
so the kit does not need to know the physical power state. For a **toggle**
codec, use `1` if the AC is plugged into the base outlet, or `2` if the IR unit
is mounted on the AC on a separate outlet.

### IR status (`custom 92 [30]`)

The response is a custom frame with subcommand `92`:

| Offset | Field |
|---|---|
| 18 | RSSI |
| 19–20 | Battery, unsigned int16 little-endian (millivolts) |
| last 6 bytes | IR unit MAC, if the packet is long enough |

Observed HPA-4911 behavior with a 3-cell IR-unit pack:

- Present and healthy: battery ~3729–3775 mV, RSSI ~55–76.
- Pack removed/unpowered: battery `0`, RSSI `129`; the IR MAC is still reported.
- The base stays online and keeps reporting HVAC status while the IR unit is
  missing. `battery=0`/RSSI `129` is therefore a “no IR unit / no signal”
  sentinel, not a real 0 mV reading.
- The reference app expects RSSI in the 1–84 range. Treat RSSI values outside
  that range as invalid/unavailable.
- The red/green LED is local to the hardware and is not exposed by the
  protocol. Software can only infer the condition from the IR status response.
- The IR unit has a recessed button: a short press reboots/re-registers it
  (useful after charging); a long press factory-resets it and requires
  re-syncing/configuration. Until it is recognized again, the base reports
  `battery=0`/RSSI `129`.
- Recovery is immediate at the kit; how quickly the daemon notices depends on
  its `ir_interval` (default 60 s; 15 s while the IR unit is missing).

## Learning mode and the beep test

There is no separate "positioning mode". The app:

1. Sends `custom 90 [1]` to enter learning mode.
2. Loops `cmd 97` with `mode=0, fan=255, flags=255, temperature=-327.68` every
   3 seconds. This special frame makes the AC beep so the installer can find
   the IR sweet spot.
3. Sends `custom 90 [0]` to leave learning mode.

The beep frame is only useful while learning mode is active. Always exit
learning mode when finished; if a client crashes, send `custom 90 [0]` again or
power-cycle the kit.

While learning mode is active, **do not use the remote for normal control**.
Only press POWER twice when prompted; other button presses can be captured as
codec input or change the AC. Leave learning mode before normal use.

Codec learning is the same flow:

1. Enter learning mode.
2. Point the original remote at the IR unit and press POWER.
3. The kit reports the detected codec via `custom 95`.
4. Press POWER again to confirm.
5. Send `custom 88 [codec, sensor]`.
6. Send `custom 100` to calibrate/store with the AC off and stopped.
7. Send `custom 90 [0]` to leave learning mode.

## IR codec table

The numbers identify IR protocol families, not necessarily brands.

| Codec | Name | Non-toggle |
|---|---|---|
| 1 | Midea | yes |
| 10 | Samsung short | yes |
| 12 | Samsung mid | yes |
| 13 | Samsung long | yes |
| 20 | Gree | yes |
| 30 | DeLonghi | yes |
| 40 | White-Westinghouse | no |
| 50 | TCL1 | yes |
| 51 | TCL2 | yes |
| 60 | LG | no |
| 70 | Hisense | no |
| 71 | Hisense old | yes |
| 80 | AUX1 | yes |
| 81 | AUX2 | no |
| 90 | Chigo | yes |
| 100 | Goodman | yes |
| 110 | Toshiba | no |
| 111 | Carrier | yes |
| 120 | RC5 | no |
| 130 | York | yes |
| 140 | Haier | yes |
| 150 | MKTECH | yes |

The app also carries per-codec limits for minimum/maximum setpoint, allowed
modes, fan, swing, and turbo. Those are UI restrictions; the kit may accept a
wider range. Implement per-codec limits before exposing a polished UI.

## WiFi provisioning

The base exposes a setup hotspot (`BGH-...`) and uses a join packet on UDP 20910
to receive WiFi credentials. The community `bgh_smart` implementation documents
the 86-byte join request (SSID 33 bytes, security, encryption, password 33
bytes) and the default setup IP `10.10.100.254`. This project may implement it
later; it is not required for day-to-day control.

## Cloud telemetry and logs

The base also sends plaintext UDP telemetry to its persisted cloud IP on port
20911. The daemon listens on 20911 and persists the useful packets.

| Command | Sub | Meaning | Stored as |
|---|---|---|---|
| 245 | first payload byte (62/66/82) | ASCII debug log (`MODE_*`, BLE, IR retry) | `debug` |
| 253 | 6 | HVAC status | existing status history |
| 255 | - | Keep-alive, no payload | not stored |
| 161 | 9 | Key request; likely expects 161/10 | `key_request` |
| 251 | 1 | Time sync: type byte + 32-bit uptime | `time_sync` |

The 17-byte header source MAC (bytes 1-6) identifies the sender; the source IP
is only a fallback. See `docs/CLOUD_LOGS.md` for the capture, payload examples,
API, and web UI.

## Unknown or partially understood packets

| Command | Observation |
|---|---|
| 242 | 46-byte capability/list response |
| 244 | Poll acknowledgement with endpoint byte |

Log them while reverse-engineering, but do not depend on them for control.

## Energy metering

The local `cmd 253` HVAC status has no power field. The app's `PowerMeter`
endpoint is excluded from local UDP status tracking, and usage/metering records
came from the cloud. Polling endpoint addresses other than `1` returns NAK on
the HPA-4911. Local energy metering is therefore very likely unavailable; use an
external metering plug if energy data is required.

## References

- `rpgrca/smart_kit_sdk` — the author's original cloud-API exploration and the
  starting point for this local-first rewrite.
- `firtman/bgh_smart` — MIT-licensed local implementation and community notes;
  cloned and studied for protocol details.
- Official BGH Smart Control Android app (interoperability analysis only).
- Community reports on codec numbers, beep procedure, and sensor selection.
- Protocol analysis and this document were produced with the OpenCode coding
  agent using DeepSeek V4.1 Flash 1017.
