# Home agent REST API

The daemon exposes a small JSON API over HTTP. It is local-only by default
(`127.0.0.1:8787`).

## Run

```bash
cp config.example.json config.json
# edit config.json with your kit IPs/MACs and a token
python -m intel_sensor_kit.daemon --config config.json
```

## Browser UI

`GET /` serves a small single-page UI. It asks for the API token and stores it in
the browser's `localStorage`. Open `http://127.0.0.1:8787/` on the same machine.

To reach it from another device, set `http.host` to `0.0.0.0` and use
`http://<machine-ip>:8787/`. Keep this on a trusted network or behind a VPN.

## Swagger UI

Open `http://127.0.0.1:8787/docs`. Click **Authorize** and enter the API token
to use `Try it out`. The raw spec is at `/openapi.json` and can be imported into
Postman, Insomnia, or another OpenAPI client.

The Swagger UI page loads its JS/CSS from the unpkg CDN, so it requires internet
access. The API itself and the built-in `/` page do not.

## Authentication

If `api_token` is set in the config, every endpoint except `/`, `/index.html`,
`/docs`, `/openapi.json`, and `/health` requires one of:

```http
Authorization: Bearer <api_token>
```

```http
X-API-Token: <api_token>
```

or a query parameter:

```text
?token=<api_token>
```

The query form exists for browser navigation and `EventSource` (which cannot set
headers). Prefer the header or the browser UI; query tokens can appear in
browser history and logs.

Keep the API on localhost or a trusted network/VPN. Do not expose it directly to
the internet.

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | Browser UI (no auth) |
| GET | `/docs` | Swagger UI (no auth; loads from CDN) |
| GET | `/openapi.json` | OpenAPI 3 document (no auth) |
| GET | `/health` | Liveness and kit count (no auth) |
| GET | `/kits` | All kit states |
| GET | `/kits/{name}` | One kit state |
| POST | `/kits/{name}/on` | Turn on in cool mode |
| POST | `/kits/{name}/off` | Turn off |
| POST | `/kits/{name}/resync` | Send subscribe, enumerate, and poll packets |
| POST | `/kits/{name}/at` | Advanced: send one HF-LPB100 AT command |
| POST | `/kits/{name}/mode` | Set mode/fan/flags/temperature |
| POST | `/kits/{name}/temperature` | Set target temperature |
| POST | `/kits/{name}/fan` | Set fan speed |
| GET | `/kits/{name}/history?limit=100` | Recent status snapshots |
| GET | `/kits/{name}/logs?limit=200&kind=debug` | Recent cloud/telemetry logs |
| GET | `/logs?limit=200&kind=debug&kit=` | Cloud logs across kits |
| GET | `/kits/{name}/report?from=&to=` | Self-contained HTML history report |
| GET | `/kits/{name}/ir` | Last IR unit status |
| POST | `/kits/{name}/ir/query` | Force an IR status query |
| POST | `/kits/{name}/learn` | Enter/leave IR learning mode |
| POST | `/kits/{name}/beep` | Send one learning-mode beep |
| POST | `/kits/{name}/codec` | Store codec and sensor mode |
| POST | `/kits/{name}/calibrate` | Calibrate vibration zero and store |
| GET | `/events` | Server-Sent Events live stream |

Malformed or negative `Content-Length` headers return `400`; request bodies
larger than 1 MiB return `413`. If an API handler raises an unexpected
exception, the server returns a JSON `500` instead of dropping the connection.

## Examples

```bash
TOKEN=change-me
BASE=http://127.0.0.1:8787

curl -s $BASE/health

curl -s -H "Authorization: Bearer $TOKEN" $BASE/kits

curl -s -H "Authorization: Bearer $TOKEN" $BASE/kits/living-room

curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mode": "cool", "temperature": 24, "fan": "medium"}' \
  $BASE/kits/living-room/mode

curl -s -H "Authorization: Bearer $TOKEN" \
  "$BASE/kits/living-room/history?limit=50"

# Live stream (EventSource-friendly query token)
curl -N "$BASE/events?token=$TOKEN"
```

## State shape

```json
{
  "name": "living-room",
  "host": "192.168.1.50",
  "mac": "ac:cf:23:00:00:01",
  "model": "HPA-4911",
  "firmware": "1.0.0.17",
  "online": true,
  "last_seen": 1710000000.0,
  "last_subscribe": 1710000000.0,
  "last_poll": 1710000000.0,
  "failures": 0,
  "last_error": null,
  "status": {
    "mode": "cool",
    "mode_raw": 1,
    "fan": "medium",
    "fan_raw": 2,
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
    "ir_mac": "fe:46:10:3e:8b:aa",
    "present": true,
    "low_battery": false,
    "age_seconds": 12.5
  }
}
```

## Mode and fan values

`mode` accepts names (`off`, `cool`, `heat`, `dry`, `fan`, `auto`) or the raw
protocol values. `fan` accepts names (`low`, `medium`, `high`, `auto`) or raw
values. `flags` is `0..255`; swing/turbo bits are `0x10` / `0x20` / `0x08`.

## Live events (SSE)

`GET /events` returns `text/event-stream`. Because browser `EventSource` cannot
set an `Authorization` header, the token may also be passed as `?token=...`.
Keep this on a trusted network/VPN.

The first event is a snapshot:

```text
event: snapshot
data: {"kits": [...]}

```

Subsequent state changes are `update` events. The payload is the current state
for that kit:

```text
event: update
data: {"name": "living-room", "status": {...}, ...}

```

A comment heartbeat (`: keepalive`) is sent when the stream is idle. The daemon
publishes updates from its tick loop, so the maximum latency is roughly
`tick_interval`.

## IR status

On startup the daemon enumerates each kit to populate `model` and `firmware`,
and asks each kit for its IR-unit status. IR status is refreshed every
`ir_interval` seconds per kit (default `60`); while the IR unit is missing the
daemon retries every 15 seconds.

The state response and `/kits/{name}/ir` include:

- `rssi` — BLE link quality; the reference app expects 1–84,
- `battery` — IR-unit pack voltage in millivolts (0 means missing/unpowered),
- `ir_mac` — IR unit MAC,
- `present` — false when `battery == 0` or RSSI is outside 1–100,
- `low_battery` — true when present and below `battery_low_mv` (default 3500),
- `age_seconds` — seconds since the last IR status response.

IR changes also publish SSE `update` events, so an open browser page refreshes
when the IR unit disappears or returns.

## Kit resync

`POST /kits/{name}/resync` sends a fresh subscription, model/firmware
enumeration, and status poll to one base. The response reports each packet:

```json
{"ok": true, "subscribe": true, "enumerate": true, "poll": true}
```

It returns `500` if none of the packets could be sent and `404` for an unknown
kit. Resync cannot wake a base that is powered off or unreachable; fix the
network/power first.

## AT commands

`POST /kits/{name}/at` is an advanced/recovery endpoint. It sends
`HF-A11ASSISTHREAD`, then `+ok`, then one AT command on a single UDP socket to
the kit's configured host (port 48899). The `+ok` reply (often `+ERR=-1` on
HPA-4911 firmware) is read and discarded so it cannot shift the command reply.
`AT+H` and `AT+WSCAN` default to `collect_all=true` because they span many
datagrams.

```bash
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"command":"AT+WMODE"}' \
  http://127.0.0.1:8787/kits/downstairs-office/at
```

```json
{
  "ok": true,
  "kit": "downstairs-office",
  "host": "192.168.100.10",
  "command": "AT+WMODE",
  "wire": "AT+WMODE\r",
  "handshake": ["+ERR=-1"],
  "replies": [
    {
      "source": "192.168.100.10",
      "text": "+ok=STA",
      "hex": "2b6f6b3d5354410d0a0d0a"
    }
  ],
  "text": "+ok=STA",
  "redacted": false
}
```

List every enabled command (about 61 datagrams):

```bash
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"command":"AT+H","collect_all":true,"timeout":4}' \
  http://127.0.0.1:8787/kits/downstairs-office/at
```

Request fields:

| Field | Default | Meaning |
| --- | --- | --- |
| `command` | required | One AT command, without CR/LF |
| `terminator` | `CR` | `CR`, `CRLF`, or `NONE` (use `NONE` only for discovery/+ok) |
| `collect_all` | auto | Read until quiet; auto for `AT+H` and `AT+WSCAN` |
| `handshake` | `true` | Send `+ok` and discard its reply first |
| `redact` | `true` | Mask `AT+WSKEY` keys and `AT+WEBU` logins |
| `timeout` | `1.5` | Seconds to wait for the reply (0.1-10) |

`AT+WSKEY` and `AT+WEBU` replies are redacted by default. Set `redact:false`
only for local debugging; the key/login is then in the response and may appear
in logs. The daemon host must be able to reach the base's LAN address or AP
address. Timeouts return `504`; malformed commands return `400`.

The Swagger page at `/docs` includes `AT+WMODE`, `AT+H`, `AT+WSCAN`,
`AT+PING`, and redacted `AT+WSKEY` examples. The same client is available on
the command line:

```bash
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 192.168.100.10 AT+WMODE
```

Golden command/reply fixtures live in `tests/golden/hf_lpb100_at.json` and are
replayed by `tests/test_at_golden.py`.

## Cloud logs

The daemon listens on UDP 20911 and persists the useful cloud/telemetry
packets:

- `cmd=245` ASCII debug text -> `kind=debug`
- `cmd=161/sub=9` key request -> `kind=key_request`
- `cmd=251` time sync -> `kind=time_sync`

Status reports (`cmd=253`) remain in the status history; keep-alives
(`cmd=255`) are not stored.

The sender is identified by the 17-byte header **source MAC** (bytes 1-6), not
just the source IP. The daemon resolves the kit by MAC first and falls back to
the configured IP; each row stores both `source_mac` and `source_ip`, and
`kit` is `null` for an unknown sender. This is why logs can be discriminated
by sender even when DHCP changes the IP.

```bash
# One kit
curl -s -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8787/kits/downstairs-office/logs?limit=5'

# All kits, debug only
curl -s -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8787/logs?kind=debug&limit=200'
```

```json
{
  "logs": [
    {
      "id": 1,
      "timestamp": 1797119558.4,
      "kit": "downstairs-office",
      "source_ip": "192.168.100.10",
      "source_mac": "aa:bb:cc:dd:ee:ff",
      "command": 245,
      "subcommand": 66,
      "kind": "debug",
      "text": "BLE NAK [41]",
      "hex": "f5..."
    }
  ]
}
```

Query parameters: `limit` (1-1000, default 200), `kind` (`debug`,
`key_request`, `time_sync`), and `kit` for `/logs`.

The base sends each notification 2-3 times; the current table stores each copy.
See [CLOUD_LOGS.md](CLOUD_LOGS.md) for the capture, payload examples, local
subscription notes, and security caveats.

## IR unit setup

The browser UI has a **Setup** button on each kit. It guides the physical
re-binding step and automates the software steps.

Endpoints used by the panel:

- `POST /kits/{name}/ir/query` — request a fresh IR status.
- `POST /kits/{name}/learn` with `{"enabled": true|false}` — enter/leave
  learning mode.
- `POST /kits/{name}/beep` — one beep frame; the UI repeats it every 3 s.
- `POST /kits/{name}/codec` with `{"codec": 0..255, "sensor": 0..255}` — store
  the codec/sensor configuration.
- `POST /kits/{name}/calibrate` — calibrate vibration zero and store.

The kit sends learned codecs as custom subcommand `95`; the daemon exposes the
latest value as `detected_codec` and publishes an SSE update when it changes.
The state also includes `learn_mode`, `configured_codec`, and
`configured_sensor`.

The physical steps cannot be issued over UDP:

1. After charging, reinsert all cells and **short-press** the IR unit button.
2. If not recognized, remove one cell, press the IR-unit link button, hold the
   base link button for ~5 s until the base LED turns red, then reinsert the
   cell.
3. Enter learning mode, point the original remote at the IR unit, and press
   POWER twice.
4. Use the beep test to position the IR unit, then set the codec/sensor and
   calibrate/store. Leave learning mode when finished.

**Do not use the remote for normal control while learning mode is active.** Only
press POWER twice when prompted; other button presses can be captured as codec
input or change the AC. Leave learning mode before normal use.

A **long press** factory-resets the IR unit and requires re-binding and codec
setup again.

## History and reports

The daemon writes a row whenever a kit's status signature changes: mode, fan,
flags, measured/target temperature, timers, or online state. It also writes a
periodic sample every `sample_interval` seconds (default `60`).

`GET /kits/{name}/report?from=...&to=...` returns a self-contained HTML report
with:

- measured vs target temperature chart (inline SVG, works offline),
- on/off bands,
- min/max/average temperatures,
- total on/off duration,
- a newest-first sample table and date-range form.

The report replaces its data every 60 seconds in place, so the chart and
summary stay current without disturbing the date inputs. Chart labels, sample
timestamps, and the date inputs are rendered in the browser's timezone; the
form submits epoch timestamps, so filtering stays correct when the server and
browser are in different timezones. Drag across the chart to zoom the time
range, or use the **1 h / 6 h / 24 h / All** buttons. **Zoom out** restores the
previous range; the current range stays in the URL. The main browser page also
auto-refreshes every 60 seconds and from SSE updates, pausing while a control
is focused.

`from` and `to` accept Unix timestamps or ISO-8601 datetimes. The default range
is the last 24 hours. The browser UI at `/` has a **Report** button; the report
URL can also carry `?token=` for direct browser access.

History is stored in SQLite at `db_path`. History `timestamp` values are Unix
time. The `last_seen`, `last_subscribe`, and `last_poll` fields in the state
response are monotonic scheduling values, not Unix timestamps.

## Not yet implemented

- WebSocket transport (SSE is available).
- User accounts and multi-home pairing.
- Schedules/notifications.

These are planned for the cloud/Android phase.
