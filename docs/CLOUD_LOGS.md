# Cloud telemetry and logs

The HPA-4911 base sends plaintext UDP telemetry to a persisted cloud IP. This
page documents the observed traffic and how the daemon ingests it.

## Sender discrimination

Every packet starts with the 17-byte Solidmation header:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 1 | protocol version |
| 1 | 6 | **source MAC** (the sender/base) |
| 7 | 6 | destination MAC (`ff:ff:ff:ff:ff:ff` for cloud packets) |
| 13 | 1 | sequence |
| 14 | 1 | source endpoint |
| 15 | 1 | destination endpoint |
| 16 | 1 | command |
| 17 | ... | subcommand/payload |

Use the **source MAC** to identify the sender, not the source IP. The MAC is
stable; the IP is DHCP-dependent. The daemon resolves the kit by MAC first and
falls back to the configured host/IP only when the MAC is unknown:

```text
source_mac -> Agent._by_mac -> kit name
source_ip  -> Agent._by_host -> kit name (fallback)
```

The log table stores both `source_mac` and `source_ip`. Logs from an unknown
sender are still stored with `kit = null` and can be read from `GET /logs`.

## Transport

```text
base:20910 -> cloud-ip:20911   UDP
header: 17 bytes, destination MAC ff:ff:ff:ff:ff:ff
encryption: none (no TLS, no HTTP, no auth)
copies: each notification is sent 2-3 times back-to-back
```

The cloud IP is persisted in NVRAM. Join subcommand 7 reads it and subcommand 8
writes it; no firmware patch is needed to redirect the base to a local
listener. Restore the original value when finished.

## Commands observed

| Command | Sub | Size | Meaning |
| --- | --- | --- | --- |
| `245` (0xF5) | `62` | 56 | AC mode/fan/flags text log |
| `245` (0xF5) | `66` | 45/29 | BLE logs (`Connection Interval`, `NAK`) |
| `245` (0xF5) | `82` | 39 | IR log (`Retry IR-Play packet..`) |
| `253` (0xFD) | `6` | 29 | HVAC status report |
| `255` (0xFF) | - | 17 | Keep-alive, no payload |
| `161` (0xA1) | `9` | 18 | Key request (likely expects `sub=10`) |
| `251` (0xFB) | `1` | 22 | Time sync (type byte + ~uptime counter) |

The daemon stores `245` as `debug`, `161/9` as `key_request`, and `251` as
`time_sync`. Status reports remain in the existing status history. Keep-alives
are intentionally not stored.

### Status report

`cmd=253/sub=6`, 12-byte payload:

```text
target 24.5: 06 01 01 00 66 08 92 09 00 00 00 00
target 24.0: 06 01 01 00 66 08 60 09 00 00 00 00
```

Decoded:

- subcommand `6`
- mode `1` = cool
- fan `1` = low
- flags `0`
- measured `0x0866` = 2150 -> 21.50 C
- target `0x0992` = 2450 -> 24.50 C (or `0x0960` = 2400 -> 24.00 C)
- timer on/off = 0

This is the same status format parsed by `protocol.parse_status`.

### Plain-text debug logs

`cmd=245` payloads are ASCII, not encrypted:

```text
>> MODE_COOL 24. FAN_MODE_LOW FLAGS=00
BLE Connection Interval = 18
BLE NAK [41]
Retry IR-Play packet..
```

The same packet family from a subscribed base also contains ambient-temperature
logs:

```text
BLELogic_UpdateAmbientTemperature: RawTemp(inst)=2600; RawTemp(avg)=2620; AdjustedTemp=2620
```

This exposes AC state, BLE connection parameters/errors, IR retry activity, and
ambient-temperature readings.

### Key request and time sync

The base sends `cmd=161/sub=9` (key request) to the cloud, likely expecting
`cmd=161/sub=10` (set key). The daemon records the request but does not answer
it. `cmd=251/sub=1` carries a type byte plus a 32-bit value (roughly uptime
seconds, not Unix epoch); the cloud may answer it. Both are open items for the
local cloud responder.

## Local subscription vs redirected cloud

The daemon's local subscription also sends status/debug packets to
`<daemon-host>:20911`. If the cloud IP is the daemon host, both paths share the
same IP/port, so a capture mixes them. To isolate cloud-only traffic, send
`JOIN_UNSUBSCRIBE` (command 161, subcommand 13) from the daemon host's
`:20911` socket; each base acknowledges with `cmd=128`. The redirected base
continues sending cloud packets; the other bases stop.

The daemon's log ingestion does not need this distinction: it stores debug
telemetry from both the subscription and the redirected cloud path and labels
the sender by MAC/IP. The cloud redirect is only needed for cloud-only packets
such as the key request.

## Daemon ingestion

`Agent.handle_packet` classifies cloud/telemetry packets with
`protocol.cloud_log_kind` before the normal state dispatch. `Daemon` installs a
log sink that persists:

```text
timestamp, kit, source_ip, source_mac, command, subcommand, kind, text, raw_hex
```

into the SQLite `cloud_logs` table. `kind` is one of `debug`, `key_request`, or
`time_sync`. The table is created automatically for existing databases.

The base sends each log 2-3 times; the current table stores each copy. A future
deduplication key could use `(source_mac, command, subcommand, text, sequence)`
or a short time window.

### API

```bash
# Per kit
curl -s -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8787/kits/downstairs-office/logs?limit=100'

# All kits, debug only
curl -s -H "Authorization: Bearer $TOKEN" \
  'http://127.0.0.1:8787/logs?kind=debug&limit=200'
```

Query parameters:

- `limit` — 1..1000, default 200
- `kind` — `debug`, `key_request`, or `time_sync`
- `kit` — only for `/logs`

Response:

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

OpenAPI: `GET /openapi.json` or `/docs`.

### Web UI

Each kit card has a **Logs** button. It fetches
`/kits/{name}/logs?limit=200` and shows the newest entries with time, kind,
source IP/MAC, and text. The panel can be refreshed independently of the kit
auto-refresh.

## Capture method

The live capture used:

1. Read the cloud IP with join subcommand 7.
2. Set it to the PC with subcommand 8.
3. Stop the daemon to free UDP 20911, listen with `IP_PKTINFO`, and record the
   real destination.
4. Send `JOIN_UNSUBSCRIBE` from the daemon host's `:20911` to isolate cloud
   traffic.
5. Trigger a harmless setpoint change (24.5 -> 24.0) and a poll.
6. Restore the cloud IP and restart the daemon.

Raw capture files contain the real MAC and BLE/IR identifiers and must stay
out of git/Engram. Keep them in a local temporary directory; this page is
sanitized. The live run kept them under
`/tmp/opencode/hpa4911-fw/` (`cloud-capture.jsonl`,
`unicast-capture.jsonl`, `unsub-capture.jsonl`, `sniff_cloud.py`).

## Security notes

- The cloud notification path is plaintext UDP with no authentication.
- Any LAN host can redirect the base's cloud IP with join subcommand 8.
- The traffic exposes the base MAC, AC state, temperatures, BLE/IR logs, and
  keep-alive timing.
- Restrict the daemon/API to trusted networks; do not expose UDP 20911 or the
  HTTP API to the internet.

## Related

- `docs/PROTOCOL.md` — packet formats.
- `docs/COMMAND.md` — AT and binary join commands.
- `docs/FIRMWARE_ANALYSIS.md` — firmware source-language/framework analysis.
