# Home agent REST API

The daemon exposes a small JSON API over HTTP. It is local-only by default
(`127.0.0.1:8787`).

## Run

```bash
cp config.example.json config.json
# edit config.json with your kit IPs/MACs and a token
python -m intel_sensor_kit.daemon --config config.json
```

## Authentication

If `api_token` is set in the config, every endpoint except `/health` requires
one of:

```http
Authorization: Bearer <api_token>
```

or

```http
X-API-Token: <api_token>
```

Keep the API on localhost or a trusted network/VPN. Do not expose it directly to
the internet.

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Liveness and kit count (no auth) |
| GET | `/kits` | All kit states |
| GET | `/kits/{name}` | One kit state |
| POST | `/kits/{name}/on` | Turn on in cool mode |
| POST | `/kits/{name}/off` | Turn off |
| POST | `/kits/{name}/mode` | Set mode/fan/flags/temperature |
| POST | `/kits/{name}/temperature` | Set target temperature |
| POST | `/kits/{name}/fan` | Set fan speed |
| GET | `/kits/{name}/history?limit=100` | Recent status snapshots |
| GET | `/kits/{name}/ir` | Last IR unit status |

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
    "ir_mac": "fe:46:10:3e:8b:aa"
  }
}
```

## Mode and fan values

`mode` accepts names (`off`, `cool`, `heat`, `dry`, `fan`, `auto`) or the raw
protocol values. `fan` accepts names (`low`, `medium`, `high`, `auto`) or raw
values. `flags` is `0..255`; swing/turbo bits are `0x10` / `0x20` / `0x08`.

## History

The daemon writes one row whenever a kit's status signature changes: mode, fan,
flags, measured/target temperature, timers, or online state. History is stored
in SQLite at `db_path`.

History `timestamp` values are Unix time. The `last_seen`, `last_subscribe`, and
`last_poll` fields in the state response are monotonic scheduling values, not
Unix timestamps.

## Not yet implemented

- WebSocket/SSE streaming (clients currently poll).
- User accounts and multi-home pairing.
- Schedules/notifications.

These are planned for the cloud/Android phase.
