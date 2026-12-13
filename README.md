# intel_sensor_kit

[![Python package][package-img]][package-url]
[![codecov][codecov-img]][codecov-url]

Local-first control for **BGH Smart Control Kit (HPA-4911)** air conditioners.

No vendor cloud. No Home Assistant. The goal is a small, well-documented
protocol library, a CLI, a home agent, an Android app, and an optional cloud
relay.

> **Status:** early development. The local UDP protocol has been validated
> against real HPA-4911 hardware. The library, CLI, and local daemon are
> implemented and unit-tested; the Android app and cloud relay are next.

## Why this exists

BGH/Solidmation discontinued the cloud service that the official app used. The
WiFi base of the HPA-4911 kit still exposes a local UDP protocol that can be
used to read state and control the air conditioner. This project captures that
protocol and builds an independent, local-first implementation.

## Hardware

The HPA-4911 kit has two units:

| Unit | Description |
|---|---|
| WiFi base | Plugs into the wall; has a pass-through outlet and a link button. Connects to 2.4 GHz WiFi and speaks UDP on ports 20910/20911. |
| IR unit | Battery-powered satellite that talks to the base over BLE and emits IR to the air conditioner. It also measures ambient temperature. A small recessed button reboots it with a short press; a long press factory-resets it. |

The protocol is implemented by the WiFi base. The IR unit is transparent to the
network.

## What works today

The protocol has been validated on real hardware for:

- discovery by unicast enumeration,
- subscription and status reception,
- polling,
- status parsing (mode, fan, flags, ambient temperature, setpoint, timers),
- IR unit status (RSSI, battery, IR MAC) with presence, low-battery, and
  last-update age,
- setpoint and power control,
- learning-mode beep test for positioning the IR unit,
- codec learning and storage,
- a multi-kit agent state layer with subscription renewal, polling fallback,
  offline detection, and control helpers,
- a CLI for discovery, status, control, IR status, learning, codec setup, and
  the beep test,
- a daemon with a token-protected REST API, SSE live events, SQLite history,
  automatic model/firmware enumeration, and periodic IR status queries.

## Components

1. **Python library** — protocol, client, and agent core (implemented).
2. **CLI** — discover, status, control, IR status, beep/learning, codec setup
   (implemented).
3. **Home agent** — daemon with REST API and SQLite history (implemented);
   WebSocket/SSE streaming is next.
4. **Android app** — local-first control through the home agent (planned).
5. **Optional cloud relay** — outbound-only connection from the home agent so
   the app works outside the house without port forwarding (planned).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the proposed design.

## Quick start

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Find kits on your LAN
.venv/bin/intel-sensor-kit discover --subnet 192.168.1.0/24

# Query one kit
.venv/bin/intel-sensor-kit status \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe

# Turn it on in cool mode at 24 C
.venv/bin/intel-sensor-kit control \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe \
  --on --temperature 24 --fan medium

# IR unit status
.venv/bin/intel-sensor-kit ir \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe

# Learning/beep workflow
.venv/bin/intel-sensor-kit learn \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe --on
.venv/bin/intel-sensor-kit beep \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe --count 5 --interval 3
.venv/bin/intel-sensor-kit learn \
  --host 192.168.1.50 --mac ac:cf:23:77:fb:fe --off
```

## Home agent daemon

The daemon keeps subscriptions alive, polls as a fallback, writes SQLite
history, and exposes a local REST API plus an SSE live event stream.

```bash
cp config.example.json config.json
# edit config.json with your kit IPs/MACs and a token
python -m intel_sensor_kit.daemon --config config.json
```

If the address is already in use, the daemon prints a clear error and exits
with status `98` instead of a traceback:

```text
intel-sensor-kit: cannot bind to 0.0.0.0:8787: Address already in use
Another daemon may already be running. Stop it, or change http.host/http.port in the config.
```

Invalid or missing configuration exits with status `78`. Other startup failures
such as an unwritable database path or UDP port 20911 being unavailable exit
with `98`. The provided systemd unit uses
`RestartPreventExitStatus=78 98`, so it will not restart-loop for these errors.

Default address: `http://127.0.0.1:8787`. See [docs/API.md](docs/API.md) for
endpoints and examples.

The API is local-only by default. Put it behind a VPN or a trusted reverse proxy
before exposing it outside the house.

### Run as a systemd user service

A unit is provided at
[`deploy/systemd/intel-sensor-kit.service`](deploy/systemd/intel-sensor-kit.service).
It runs as the current user and reads
`~/src/intel_sensor_kit/config.local.json`.

The easiest install is the helper script:

```bash
cd ~/src/intel_sensor_kit
./deploy/install.sh
```

It creates `.venv`, installs `requirements.txt`, installs the unit for the
current checkout, enables lingering, and starts the service. Use
`--skip-deps` when the environment is already installed. It refuses to run
without `config.local.json`.

Lingering makes the service start at boot even when you are not logged in.
Check it with:

```bash
systemctl --user status intel-sensor-kit.service
journalctl --user -u intel-sensor-kit.service -f
```

The unit sets `StateDirectory=intel_sensor_kit`, so runtime state lives in
`~/.local/state/intel_sensor_kit/` instead of the repository. Set `db_path` in
`config.local.json` to the absolute database path, for example:

```json
"db_path": "/home/roberto/.local/state/intel_sensor_kit/intel_sensor_kit.sqlite3"
```

Remove the service with:

```bash
./deploy/uninstall.sh
```

That keeps `config.local.json`, history, and `.venv` by default. Add `--purge`
to remove the state directory and virtualenv as well.

See [`deploy/systemd/README.md`](deploy/systemd/README.md) for the manual
commands and service details.

## Browser UI

Open:

```text
http://127.0.0.1:8787/
```

Enter the API token (`test-token` in `config.local.json`) in the page. The token
is stored in this browser's `localStorage`, so you only enter it once per
browser.

Each kit card has a **Setup** button for IR-unit binding/resync guidance,
learning mode, the beep test, codec detection, codec/sensor storage, and
calibration. A long press of the IR unit button factory-resets it; use the
Setup panel only after re-binding it.

Each card also has a **Resync** button. It sends a fresh subscription,
model/firmware enumeration, and status poll to that base. Use it after a base
reconnects or when the displayed state looks stale; it cannot wake a base that
is powered off or unreachable on the network.

Each card also has a **Logs** button. It shows the base's persisted
cloud/telemetry debug logs (plaintext UDP 20911), with the sender IP/MAC and
the decoded text. See [docs/CLOUD_LOGS.md](docs/CLOUD_LOGS.md).

Raw browser URLs can also use a query token:

```text
http://127.0.0.1:8787/kits?token=test-token
```

Prefer the page or the `Authorization: Bearer ...` header for normal use; query
tokens can appear in browser history and logs.

To use the UI from another device on the same LAN, change `http.host` in the
config to `0.0.0.0`, restart the daemon, and open
`http://<machine-ip>:8787/`. Do this only on a trusted network or behind a VPN.

## Swagger API docs

With the daemon running:

```text
http://127.0.0.1:8787/docs
```

The raw OpenAPI document is at:

```text
http://127.0.0.1:8787/openapi.json
```

The spec includes `POST /kits/{name}/at` with request/response examples for
`AT+WMODE`, `AT+H`, `AT+WSCAN`, `AT+PING`, and redacted `AT+WSKEY`. It is an
advanced recovery endpoint; the daemon host must be able to reach the base on
its LAN or AP address.

Click **Authorize** in Swagger UI and enter the API token for protected
endpoints. The page loads Swagger UI from the unpkg CDN, so it needs internet
access. If you are offline, use the built-in `/` page or `docs/API.md`.

## History and reports

The daemon records status changes plus a periodic sample every
`sample_interval` seconds (default `60`). Each kit has a self-contained HTML
report with:

- measured vs target temperature chart (inline SVG, no CDN needed),
- on/off bands,
- min/max/average temperatures,
- total on/off time,
- a newest-first sample table.

The report refreshes its data every 60 seconds in place, without resetting the
date form. The main browser page also auto-refreshes and uses SSE updates,
pausing while you are editing a control.

Open the browser UI at `/` and click **Report**, or go directly to:

```text
http://127.0.0.1:8787/kits/<kit-name>/report?token=<api-token>
```

The report form lets you choose the date range. `from`/`to` accept Unix
timestamps or ISO-8601 datetimes; the default is the last 24 hours. Times in
the chart, sample table, and form are shown in your browser's timezone, and the
form submits absolute epoch timestamps so the filter matches the browser even
when the server runs in a different timezone. Drag across the chart to zoom the
time range, use the **1 h / 6 h / 24 h / All** buttons for quick ranges, and
**Zoom out** to restore the previous range.

## Cloud telemetry logs

The base sends plaintext UDP telemetry to its persisted cloud IP on port 20911.
The daemon listens on 20911 and persists the useful packets:

- `cmd=245` — ASCII debug text (AC mode/fan, BLE, IR retry)
- `cmd=161/sub=9` — key request
- `cmd=251` — time sync

Status reports remain in the status history; keep-alives (`cmd=255`) are not
stored. The sender is identified by the packet header **source MAC** (bytes
1-6); the source IP is only a fallback. Every row stores both, so logs remain
attributable when DHCP changes the address.

The web UI has a **Logs** panel on each kit card. The API exposes:

```text
GET /kits/{name}/logs?limit=200&kind=debug
GET /logs?limit=200&kind=debug&kit=<name>
```

See [docs/CLOUD_LOGS.md](docs/CLOUD_LOGS.md) for the capture, payload examples,
and the local-cloud notes, and
[docs/FIRMWARE_ANALYSIS.md](docs/FIRMWARE_ANALYSIS.md) for the firmware
source-language/framework analysis.

## Firmware and recovery

The separate firmware toolkit is for the base/Wi-Fi unit, not the IR blaster:

```bash
.venv/bin/python -m intel_sensor_kit.firmware --help
```

It can open `iweb.html`, query/reset the HF-LPB100 web login in AP mode, send
arbitrary AT commands (`firmware at`), list and download official Solidmation
firmware, flash a guarded image with a dry run, read/redirect the cloud
notification IP, capture redirected UDP traffic, and analyse/disassemble a
firmware image. Flashing and configuration changes
require `--yes`; see [docs/FIRMWARE.md](docs/FIRMWARE.md) for the full
procedure and safety notes.

### HF-LPB100 AT commands

The base exposes an ASCII AT interface on **UDP 48899**. The framing is strict:

```text
HF-A11ASSISTHREAD        (no CR/LF)
+ok                      (lowercase, silent, no CR/LF)
AT+COMMAND\r             (uppercase, single CR only)
```

All three steps must use the **same UDP source socket**. The AT mode window is
short, and UDP replies can arrive late, be missed, or be affected by other
commands. Key commands:

| Command | Purpose |
| --- | --- |
| `AT+H` | List the commands enabled in this build |
| `AT+VER` | Read the firmware version |
| `AT+WEBU` | Read the `iweb.html` login |
| `AT+WEBU=user,pass` | Set the login; verify and reboot with `AT+Z` |
| `AT+Z` | Reboot the Wi-Fi module |
| `AT+WMODE`, `AT+WSCAN`, `AT+WSSSID`, `AT+WSKEY` | Wi-Fi station settings |
| `AT+WAP`, `AT+WAKEY`, `AT+LANN` | AP settings |
| `AT+UPURL`, `AT+UPFILE` | OTA URL and filename |
| `AT+RELD` | Factory-reset module settings — destructive |

See [docs/COMMAND.md](docs/COMMAND.md) for the full command catalog, error
codes, and framing notes.

From Python, use the same session logic:

```bash
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 192.168.100.10 AT+WMODE
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 192.168.100.10 --collect-all --timeout 4 AT+H
```

The daemon exposes it as `POST /kits/{name}/at` (see `docs/API.md`).
Sanitized golden command/reply fixtures and replay tests live in
`tests/golden/hf_lpb100_at.json` and `tests/test_at_golden.py`.

## Android app

The `android/` directory contains a Kotlin + Jetpack Compose app that talks to
the daemon over the local REST/SSE API. It shows live status for every kit,
lets you turn units on/off, change mode, fan, and target temperature, and opens
the HTML report in the phone browser.

Build and test it with the included Gradle wrapper:

```bash
cd android
export JAVA_HOME=/path/to/jdk-17   # Android Studio's bundled JBR works
./gradlew testDebugUnitTest assembleDebug
```

The debug APK is written to `android/app/build/outputs/apk/debug/`.

- **Emulator:** the daemon URL is `http://10.0.2.2:8787`; start the daemon on
  the host first.
- **Physical phone:** set the daemon `http.host` to `0.0.0.0`, use the
  computer's LAN address (for example `http://192.168.100.7:8787`), and enter
  the same API token in the app settings.
- **Base tools:** the **Base** action opens direct base-AP tools with two tabs.
  - **Wi-Fi setup:** discovers the base MAC, scans 2.4 GHz networks (binary
    join subcommand 5), and sends the binary join subcommand 3 with the
    SSID/security/encryption/password. It waits for the MCU's 17-byte `0x80`
    acknowledgement. This is the step that finishes provisioning;
    `AT+WSSSID`/`AT+WSKEY` only configure the Wi-Fi module. After a successful
    join the setup AP disappears, so reconnect the phone to the home Wi-Fi.
  - **Advanced:** the `AT+WEBU` web-login tools, a free-form AT console
    (UDP/TCP, CR/CRLF/none, `HF-A11ASSISTHREAD` → `+ok` handshake), an
    `iweb.html` WebView with Basic auth, and firmware download/select/flash.
    Broadcast is off by default, the `+ok` handshake reply is read and
    discarded, and `AT+H` is collected until quiet.
  The phone must be on the base AP for AP-mode recovery; the daemon connection
  is not used for these actions. The same Wi-Fi tab also works against the
  base's LAN address once it is on the home network.
- **Resync:** each kit card has a **Resync** button that asks the daemon to send
  subscribe, enumerate, and poll packets to that base.

Cleartext HTTP is allowed for local daemon access. Do not expose the daemon to
the internet without HTTPS or a reverse proxy.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest
.venv/bin/python -m ruff check src tests
```

`requirements.txt` installs the package in editable mode plus the test, lint,
and mutation-testing tools (`pytest`, `pytest-cov`, `ddt`, `ruff`, and
`mutmut`).

Mutation testing:

```bash
# Full run; this writes the mutants/ working directory (gitignored).
.venv/bin/mutmut run

# Show surviving mutants, or every mutant with its status.
.venv/bin/mutmut results
.venv/bin/mutmut results --all true
```

The mutmut configuration lives in `setup.cfg` and runs the pytest suite.

At the last full run (before the startup edge-case tests): **4,178 mutants,
3,315 killed, 837 survived, 4 timeouts, 22 skipped** (about 79.8% of non-skipped
mutants killed). Most survivors are argparse help/description text, SVG layout
and HTML string formatting, and defensive/error-message branches. Prefer
behavioral tests when adding coverage; do not chase help-text or purely visual
mutations.

Tests use a fake transport and never touch real hardware. The protocol,
client, agent, API, and daemon layers are covered by unit tests; integration
tests against a real kit will be added separately.

CI runs Ruff and Pytest on Python 3.10–3.13, enforces 90% coverage, and uploads
`coverage.xml` as an artifact.

Session handoff notes, runtime parameters, and restore steps are in
[AGENT.md](AGENT.md).

## Protocol documentation

- [Protocol reference](docs/PROTOCOL.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Firmware and recovery tools](docs/FIRMWARE.md)
- [HPA-4911 AT command reference](docs/COMMAND.md)

## Safety and security

- The local UDP protocol has **no authentication**. Keep it on a trusted LAN.
- Do not expose UDP ports 20910/20911 to the internet.
- Learning mode changes the IR configuration. Always exit it with
  `custom 90 [0]` when finished.
- While learning mode is active, only press POWER twice with the original
  remote as prompted. Do not use the remote for normal control until learning
  mode is off; other presses can be captured as codec input or change the AC.
- The codec must match the air conditioner. Relearn from the original remote
  when in doubt.
- After charging the IR unit, a **short press** of its recessed button
  reboots/re-registers it. A **long press** factory-resets it and requires
  re-syncing and codec setup; use it only intentionally.
- If the base is online but IR shows `present: false`, check the batteries and
  try a short press. The daemon retries IR status every 15 seconds while the
  unit is missing; no daemon restart is needed.

## Credits

This project builds on earlier work by the author and the community:

- [rpgrca/smart_kit_sdk](https://github.com/rpgrca/smart_kit_sdk) — the
  author's original Python exploration of the BGH/Solidmation cloud API (2023).
  It is the starting point and motivation for this local-first rewrite.
- [firtman/bgh_smart](https://github.com/firtman/bgh_smart) — MIT-licensed Home
  Assistant integration and the original local UDP implementation, cloned and
  studied for the protocol details.
- The contributors to the `bgh_smart` issues who documented the HPA-4911
  linkage, codec, and beep procedures.
- Interoperability analysis of the official BGH Smart Control Android app,
  used only to understand the local protocol.
- [OpenCode](https://opencode.ai) with DeepSeek V4.1 Flash 1017 — the AI coding
  agent used for protocol analysis, implementation, tests, documentation, the
  Android app, and deployment.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details.

## License

MIT. See [LICENSE](LICENSE).

[package-img]: https://github.com/rpgrca/intel_sensor_kit/actions/workflows/python.yml/badge.svg
[package-url]: https://github.com/rpgrca/intel_sensor_kit/actions/workflows/python.yml

[codecov-img]: https://codecov.io/gh/rpgrca/intel_sensor_kit/branch/main/graph/badge.svg?token=VvBWGVAXZN
[codecov-url]: https://codecov.io/gh/rpgrca/intel_sensor_kit


