# AGENT.md — session handoff and restore notes

This file records the state of the `intel_sensor_kit` project at the end of the
2026-12-10/11 work session. It is intended for a future coding agent or
developer who needs to resume the work without re-discovering the environment,
decisions, and device details. It is a working handoff, not end-user
documentation.

## Project status

`intel_sensor_kit` is a local-first replacement for the discontinued
BGH/Solidmation Smart Control Kit (HPA-4911) ecosystem:

- Python protocol library, CLI, and always-on daemon.
- Token-protected REST API, SSE live events, SQLite history/cloud logs,
  HTML/SVG reports
  with browser-local times, drag-to-zoom, and quick time ranges.
- Firmware/recovery toolkit for the base: `iweb.html`, HF-LPB100 web login,
  official image download/flash, cloud-IP redirection, capture, analyse.
- Firmware analysis notes (C, ARMv7-M/Thumb-2, High-Flying HSF V1.50, lwIP,
  app modules): `docs/FIRMWARE_ANALYSIS.md`.
- Python/daemon AT client (`intel_sensor_kit.at`): discovery -> `+ok` ->
  command, handshake-reply discard, source filtering, multi-datagram
  collection, and redaction; exposed as `POST /kits/{name}/at` and
  `firmware at`.
- Golden AT command/reply fixtures and replay tests in `tests/golden/` and
  `tests/test_at_golden.py`.
- Cloud telemetry log ingestion: UDP 20911 debug/key/time packets, attribution
  by header source MAC, SQLite `cloud_logs`, `GET /kits/{name}/logs` and
  `GET /logs`, and a web **Logs** panel.
- Kotlin + Jetpack Compose Android app that controls kits and opens reports.
- Android **Base tools** screen with two tabs. **Wi-Fi setup** discovers the
  base MAC, scans networks (join subcommand 5), and sends join subcommand 3
  (SSID + security 3/WPA2 + encryption 4/AES + key), waiting for the 17-byte
  `0x80` ACK; this is the MCU-level provisioning step. **Advanced** has
  `AT+WEBU` retrieve/set, a free-form AT console (UDP/TCP, CR/CRLF/none,
  `+ok` reply discarded, `AT+H` collected until quiet, broadcast off by
  default), in-app `iweb.html` with Basic auth, and firmware
  download/select/flash over the base AP.
- No Home Assistant and no vendor cloud dependency.

At the end of this session:

- Python test suite: **386 passed, 104 subtests**, `ruff` clean. Coverage is
  high in the core daemon modules; the large `firmware.py` CLI is the main
  uncovered surface.
- Android JVM tests: **41 passed**; debug APK built and installed on the phone.
- Mutation testing: `mutmut 3.10` focused runs on `protocol.py`, `agent.py`,
  `daemon.py`, `history.py`, and `api.py`. The new cloud-log paths are covered;
  remaining survivors are mostly SQL-case, error-message, config-validation, or
  parser-branch equivalents.
- Daemon runs as a systemd user service with lingering enabled.
- SQLite history and cloud logs live outside the repository.
- Android app is live over the home LAN and the report page works on the phone.

## Repository and references

| Purpose | Path | Remote |
| --- | --- | --- |
| Active project | `~/src/intel_sensor_kit` | `git@github.com:rpgrca/intel_sensor_kit.git` |
| Original project (author, 2023) | `~/src/smart_kit_sdk` | `git@github.com:rpgrca/smart_kit_sdk.git` |
| Cloned reference | `~/src/bgh_smart` | `git@github.com:firtman/bgh_smart.git` |

- The original `smart_kit_sdk` repository is archived/untouched. Do not modify
  it as part of this project.
- `firtman/bgh_smart` was cloned and studied for local UDP protocol details.
  It is MIT-licensed; see `THIRD_PARTY_NOTICES.md`.
- The active repository is on branch `main`; the user uploads/pushes manually.
  **Never push** from an agent session.

## Session parameters

| Parameter | Value |
| --- | --- |
| Session date | 2026-12-10/11, timezone `-03` |
| Host user | `roberto` |
| Host name | `desktop` |
| OS / kernel | Ubuntu, Linux `7.0.0-48-generic` |
| systemd | 259 (system + user manager) |
| Python | 3.14.4 in `.venv`; project declares Python 3.10+ |
| Active repo | `~/src/intel_sensor_kit` |
| Package | `intel_sensor_kit` |
| Daemon service | `intel-sensor-kit.service` (systemd **user** unit) |
| Daemon URL | `http://<host-lan-ip>:8787` (current host `192.168.100.7`) |
| API token | In `config.local.json`; never commit it |
| SQLite path | `~/.local/state/intel_sensor_kit/intel_sensor_kit.sqlite3` |
| Android SDK | `/home/roberto/android-sdk` |
| Java for Gradle | `/opt/android-studio/jbr` (JDK 17) |
| Gradle / AGP / Kotlin | 8.7 / 8.2.2 / 1.9.22 |
| Android SDK levels | compileSdk/targetSdk 34, minSdk 26 |
| Android app id | `com.intelsensorkit.app` |
| Emulator AVD | `bgh_restore` (API 33, x86_64) |
| Physical phone | moto g15, Android 15 (API 35), arm64 |
| Phone app server | `http://192.168.100.7:8787` (configured in app settings) |
| IR poll interval | 60 s healthy; 15 s while the IR unit is missing |
| Low-battery threshold | 3500 mV (`battery_low_mv`, 3-cell NiMH pack) |

Network facts from the session:

- Host LAN address: `192.168.100.7/24`.
- Phone Wi-Fi address: `192.168.100.2/24`.
- UFW is active with `DEFAULT_INPUT_POLICY=DROP`; port 8787 was explicitly
  allowed with `sudo ufw allow 8787/tcp`.
- Kit room suffixes in the config: `.5` upstairs office, `.6` gaming room,
  `.8` kitchen, `.9` bedroom, `.10` downstairs office. Full IPs/MACs and the
  token are only in the gitignored `config.local.json`.
- `.10` is configured with codec `50`, sensor `0`.
- `.6` still needed physical relearn/beep/aim verification at session end.

### IR-unit battery behavior (observed 2026-12-11)

The IR unit uses a **3-cell rechargeable pack**. Present readings were
~3729–3775 mV (~1.24 V per cell), consistent with 3xNiMH. The exact chemistry
was not confirmed beyond “rechargeable”.

Battery-removal test on the downstairs office kit (`.10`):

- Removing the pack caused IR status to report `battery=0` and eventually
  `RSSI=129`; the IR MAC stayed the same.
- The base remained **online** and kept reporting HVAC status; only the IR
  unit was unavailable.
- Recovery after reinsertion was immediate at the kit; the IR unit may need a
  short press of its recessed button to be recognized again after charging.
- Before the fix, the daemon kept the previous value until its 300 s IR poll.
  It now polls every 60 s, retries every 15 s while the unit is absent, and
  publishes SSE updates on IR changes.
- The red/green LED is local to the hardware and not exposed by the protocol.

#### IR-unit button

- **Short press:** reboots/re-registers the IR unit. Use this after charging if
  the base does not recognize it. No reconfiguration is needed.
- **Long press:** factory-resets the IR unit. It then needs to be re-synced and
  its codec/sensor configuration set up again (the CLI `learn` flow and the
  original remote are the recovery path).
- Until the base recognizes the unit again it reports `battery=0`/`RSSI=129`,
  so the software shows `present: false`. It cannot distinguish “not
  recognized” from “battery missing”; a short press plus the 15 s retry is the
  normal recovery path. No daemon restart is required.

Implication: `battery=0` / RSSI outside 1–84 means “IR unit offline or battery
missing.” The API now exposes `present`, `low_battery`, and `age_seconds`; the
browser and Android app warn instead of showing a raw `0 mV`. IR polling is
60 s normally and 15 s while missing, and IR changes publish SSE updates.
`battery_low_mv` defaults to 3500 (1.17 V/cell for the 3-cell NiMH pack); tune
it if the red light appears at a different voltage.

## Runtime layout

### Home agent

```bash
cd ~/src/intel_sensor_kit
.venv/bin/python -m intel_sensor_kit.daemon --config config.local.json
```

The systemd user unit runs exactly this command with
`WorkingDirectory=%h/src/intel_sensor_kit` and reads
`%h/src/intel_sensor_kit/config.local.json`.

The daemon:

- keeps kit subscriptions alive and polls as a fallback,
- records status changes plus a periodic sample every `sample_interval`
  seconds (default 60),
- writes SQLite history,
- exposes REST + SSE on `http.host`/`http.port`,
- serves the browser UI, OpenAPI spec, and HTML reports.

If the HTTP address is busy, it prints a clear error and exits with status
`98`; the unit has `RestartPreventExitStatus=98` so it does not restart-loop.

### systemd user service

Unit source: `deploy/systemd/intel-sensor-kit.service`  
Installed unit: `~/.config/systemd/user/intel-sensor-kit.service`  
Lingering: enabled (`Linger=yes`), so it starts at boot without a login.

The unit uses `%h/src/intel_sensor_kit` paths; adjust `WorkingDirectory` and
`ExecStart` if the repository moves.

```bash
systemctl --user status intel-sensor-kit.service
systemctl --user restart intel-sensor-kit.service
journalctl --user -u intel-sensor-kit.service -f
loginctl show-user "$USER" -p Linger
```

The unit sets `StateDirectory=intel_sensor_kit`, which creates
`~/.local/state/intel_sensor_kit/` and permits writes under
`ProtectSystem=strict`. `db_path` in `config.local.json` points there.

`ProtectKernelModules=yes` must stay out of the user unit on this system: it
causes `status=218/CAPABILITIES` (`Failed to drop capabilities: Operation not
permitted`). The provided unit intentionally omits it.

### Configuration

`config.local.json` is gitignored and holds the real values:

- `api_token`
- `db_path` (currently `/home/roberto/.local/state/intel_sensor_kit/intel_sensor_kit.sqlite3`)
- `http.host` (`0.0.0.0` for LAN/phone access) and `http.port` (`8787`)
- `tick_interval`
- kit names, hosts, MACs, and per-kit intervals

`config.example.json` is the committed template. Do not commit
`config.local.json`, SQLite files, logs, or secrets.

### Network / firewall

Phone access requires the daemon to bind `0.0.0.0` and the host firewall to
allow the port. The session used:

```bash
sudo ufw allow 8787/tcp
```

For tighter security, restrict it to the LAN and change the API token:

```bash
sudo ufw delete allow 8787/tcp
sudo ufw allow from 192.168.100.0/24 to any port 8787 proto tcp
```

## Protocol and device notes

Full details are in `docs/PROTOCOL.md`; this is only the orientation summary.

- Commands to a kit: UDP `<kit-ip>:20910`.
- Status/debug broadcasts: UDP `255.255.255.255:20911`.
- A client binds UDP 20911, subscribes to the kit, and sends commands to 20910.
- Header carries MAC addresses; replies are unicast back to the source port.
- Key commands: `253` status report, `97` set mode, `162` custom commands.
- IR setup uses `custom 88 [codec, sensor]`; codec `50` is used for the
  non-toggle AC setup, with sensor `0`.
- Learning/beep and IR details are in `docs/PROTOCOL.md`.
- The local UDP protocol has **no authentication**; keep it on a trusted LAN.
  Do not expose UDP 20910/20911 to the internet.

The vendor cloud REST API is dead; local UDP is the control path. The old phone
database could not be recovered (no root, `adb backup` blocked for targetSdk
33, Google restore is device-bound), so old cloud history is gone. Local
history starts from this project's daemon.

## API, reports, and browser UI

With the daemon running:

- UI: `http://<host>:8787/`
- Health: `GET /health`
- Kits: `GET /kits`, `GET /kits/{name}`
- History: `GET /kits/{name}/history?limit=100`
- Report: `GET /kits/{name}/report?from=&to=`
- Resync: `POST /kits/{name}/resync` (subscribe + enumerate + poll)
- AT: `POST /kits/{name}/at` (advanced HF-LPB100 command, Swagger examples)
- Logs: `GET /kits/{name}/logs?limit=200&kind=debug`; `GET /logs?kit=&kind=`
- SSE: `GET /events`
- OpenAPI: `GET /openapi.json`; Swagger UI: `GET /docs`

Authentication is `Authorization: Bearer <token>` or `?token=<token>`.
Prefer the header or the browser UI; query tokens appear in history/logs.

Resync sends a fresh subscribe, enumerate, and poll to one base; the web and
Android kit cards have a **Resync** button. It cannot wake a powered-off or
unreachable base. On 2026-12-12 the downstairs-office resync returned 200 but
the base was offline at `192.168.100.10` (ping and UDP both failed), so no
state update arrived.

Reports are self-contained HTML with an inline SVG (no CDN), measured/target
lines, on/off bands, summary cards, a newest-first sample table, and a
date-range form. `from`/`to` accept Unix timestamps or ISO-8601; the default is
the last 24 hours. Times are rendered in the browser's timezone.

## Firmware and recovery

`src/intel_sensor_kit/firmware.py` is the separate toolkit; run it with
`.venv/bin/python -m intel_sensor_kit.firmware` (or `hpa4911-firmware` after an
editable reinstall). See `docs/FIRMWARE.md`. Mutating commands are dry-run
unless `--yes` is passed.

Observed on the local units:

- Base firmware is `HPA-4911 1.0.0.17`, the latest published image.
- Enumeration also reports `HPA-4911-BLE 1.0.0.4`, `HPA-4910 1.0.0.7`, and
  `HPA-4910-BIOS 1.5`.
- Vendor catalog: `http://downloads.solidmation.com/FirmwareCatalog.txt`;
  image: `http://downloads.solidmation.com/HPA-4911-WEB.bin`.
- Current cloud notification IP is `54.94.173.66`; readable/writable with join
  subcommands 7/8 (`cloud-get` / `cloud-set`), no firmware patch needed.
- Base uses an HF-LPB100 Wi-Fi module. LAN `/iweb.html` requires Basic auth;
  the login is stored by `AT+WEBU` and is not the Solidmation token. AP mode
  uses `HF-LPB100-AP` / `12345678`, web IP `10.10.100.100` (or `.254`).
- Official app upload: multipart POST to `/data_success.html` with
  `CMD=SW_UPLOAD` and `files`; likely performed in AP mode without auth.
- No network firmware dump; the vendor image is the application update. Full
  flash dump needs the NOR flash removed/read externally.
- 2026-12-12: phone on base AP `10.10.100.150`; base `10.10.100.254`; LAN
  `iweb.html` 401 with the old guesses. The AT console handshake
  (`HF-A11ASSISTHREAD` → `+ok` → `AT+...\r`, same UDP socket) worked. The
  `+ok` reply is often `+ERR=-1` on this firmware; read and discard it or it
  becomes the next command's reply and shifts every later response.
  `AT+WEBU` returned the web login (use it in Base tools/WebView, not recorded
  here). Some `AT+WEBU=...` attempts returned `+ERR=-1` even when the change
  applied; verify with another `AT+WEBU` and reboot with `AT+Z`. `AT+WEBVER`
  was not enabled.
- 2026-12-12 (later): `downstairs-office` stayed in AP/AP+STA with a green
  blink after `AT+WSSSID`/`AT+WSKEY`/`AT+WMODE=STA` + `AT+Z`, even though it
  was reachable on the LAN at its DHCP address and `AT+PING=8.8.8.8` returned
  `+ok=Success`. `AT+WMODE` reported AP, `AT+WSLK` Disconnected, and
  `AT+WSCAN` (STA-only) returned nothing, while a healthy base's `AT+WSCAN`
  saw the downstairs setup AP. The missing step was the MCU's binary join
  (command 161/subcommand 3): with the stored SSID/key and security 3,
  encryption 4, it returned the 17-byte `0x80` ACK; then `AT+WMODE` became
  STA, `AT+WSLK` showed the home SSID, the setup AP disappeared, and the
  blink stopped. The join reset the AC state to off; Resync restored it.
  The official app's cloud registration/verification is separate and cannot
  complete while `54.94.173.66` is unreachable; it is not needed for the join.
- 2026-12-12 (AT verification): the AT client and `POST /kits/{name}/at` were
  run against the downstairs unit after the join. `AT+WMODE` returned
  `+ok=STA`, the `+ok` handshake reply `+ERR=-1` was discarded, `AT+H`
  collected 61 replies, and `AT+WSKEY` was redacted. The verified command list
  and sanitized replies are in `docs/COMMAND.md` section 8 and
  `tests/golden/hf_lpb100_at.json`; `tests/test_at_golden.py` replays them.
- 2026-12-12 (cloud capture): redirected the downstairs base's persisted cloud
  IP to the PC with join subcommands 8/7, unsubscribed all bases from the
  daemon host's `:20911` to isolate cloud traffic, and captured plaintext UDP
  20911 telemetry. The base sends `cmd=245` ASCII debug logs, `cmd=253/6`
  status, `cmd=255` keep-alive, `cmd=161/9` key request, and `cmd=251/1` time
  sync. The sender is the header source MAC (bytes 1-6); the source IP is a
  fallback. The daemon now stores debug/key/time packets in `cloud_logs`,
  exposes `GET /kits/{name}/logs` and `GET /logs`, and the web UI has a
  **Logs** panel. Raw captures are in `/tmp/opencode/hpa4911-fw` and must stay
  out of git; the sanitized notes are in `docs/CLOUD_LOGS.md`.

### AT command reference

The full catalog is in `docs/COMMAND.md` (sanitized: no device MAC or
credentials). The essentials:

```text
HF-A11ASSISTHREAD        # discovery, no CR/LF
+ok                      # lowercase, silent, no CR/LF, same UDP socket
AT+COMMAND\r             # uppercase, single CR only
```

| Area | Commands |
| --- | --- |
| System | `AT+H`, `AT+VER`, `AT+WEBU`, `AT+WEBU=user,pass`, `AT+Z`, `AT+ENTM`, `AT+RELD` |
| STA Wi-Fi | `AT+WMODE`, `AT+WSCAN`, `AT+WSSSID`, `AT+WSKEY`, `AT+WSLK`, `AT+WSLQ`, `AT+WANN`, `AT+PING` |
| Module mode | `AT+MDCH`, `AT+SMTLKST`, `AT+WALKIND` |
| AP | `AT+WAP`, `AT+WAKEY`, `AT+LANN` |
| Sockets/OTA | `AT+NETP`, `AT+SOCKB`, `AT+UPURL`, `AT+UPFILE` |

Error codes: `+ERR=-1` bad format/expired AT mode; `-2` unsupported; `-3` bad
parameter; `-4` not permitted in the current mode. Common causes of `-1`:
missing CR, LF/CRLF, lowercase `at+`, trailing space, or sending too late after
`+ok`. `AT+RELD` can erase the Solidmation socket configuration; avoid it.

The same session is implemented in `src/intel_sensor_kit/at.py`:

```bash
.venv/bin/python -m intel_sensor_kit.firmware at --host <base> AT+WMODE
.venv/bin/python -m intel_sensor_kit.firmware at --host <base> \
  --collect-all --timeout 4 AT+H
```

The daemon exposes it as `POST /kits/{name}/at` with Swagger examples. It
discards the `+ok` reply, filters replies by source, and collects
`AT+H`/`AT+WSCAN` until quiet. `AT+WSKEY` and `AT+WEBU` replies are redacted by
default.

Golden fixtures live in `tests/golden/hf_lpb100_at.json` and are replayed by
`tests/test_at_golden.py`. The fixture is sanitized (`<MAC>`, `<KEY>`, etc.) and
records the commands actually exercised against the unit; see
`docs/COMMAND.md` section 8.

Field notes:

- Use one UDP source socket; the AT window is short.
- UDP replies can be late, missed, or mixed with other commands. Do not assume
  a strict request/reply pairing.
- Set the web login with `AT+WEBU=user,pass`, verify with `AT+WEBU`, then
  `AT+Z` to reboot (`+ERR=-1` can occur even when the set applied).
- The Android AT console auto-fills `+ok=user,pass` replies and italicizes
  synthetic `// ...` comments. It does not record the web password.
- AP mode may expose `/iweb.html` without Basic auth on some revisions; do not
  leave the AP open.

## Android app

Location: `android/`  
Package: `com.intelsensorkit.app`  
Debug APK: `android/app/build/outputs/apk/debug/app-debug.apk`

```bash
cd ~/src/intel_sensor_kit/android
export JAVA_HOME=/opt/android-studio/jbr
export ANDROID_SDK_ROOT=/home/roberto/android-sdk
./gradlew testDebugUnitTest assembleDebug
```

The app:

- reads daemon URL and token from its own settings (SharedPreferences),
- fetches `/kits`, then streams `/events` and merges snapshot/update events,
- shows measured/target temperatures, mode/fan chips, on/off controls,
  target ±0.5 °C, IR diagnostics, and a Report button,
- retries SSE after 5 seconds on failure,
- opens the HTML report in the phone browser.

Cleartext HTTP is enabled for local daemon access. Emulator uses
`http://10.0.2.2:8787`; a physical phone uses the host LAN address. The phone
was installed and verified over Wi-Fi with the daemon at
`http://192.168.100.7:8787`.

Useful ADB notes:

- USB-only fallback when the firewall blocks the LAN:
  `adb reverse tcp:8787 tcp:8787`, then use `http://127.0.0.1:8787`.
- Remove forwarding with `adb reverse --remove-all` before calling a test
  “Wi-Fi verified”.
- Seeding app preferences on a debug build: `adb push` the XML to
  `/data/local/tmp`, then
  `adb shell run-as com.intelsensorkit.app cp ...` into
  `/data/user/0/com.intelsensorkit.app/shared_prefs/`. Redirecting with
  `run-as ... sh -c 'cat > ...'` fails with permission denied.

## Tests and CI

Python:

```bash
cd ~/src/intel_sensor_kit
.venv/bin/python -m pytest
.venv/bin/python -m ruff check src tests
```

- 386 tests, 104 subtests at session end.
- Mutation baseline (last full run, before the startup edge-case batch): 4,178
  mutants, 3,315 killed, 837 survived, 4 timeouts, 22 skipped (~79.8%).
- mutmut configuration is in `setup.cfg`; `requirements.txt` installs mutmut.
- Unit tests use a fake transport; they never touch real hardware.
- CI runs Ruff + Pytest on Python 3.10–3.13, enforces 90% coverage, and
  uploads `coverage.xml`.

Android:

```bash
cd android
JAVA_HOME=/opt/android-studio/jbr ./gradlew testDebugUnitTest assembleDebug
```

- 21 JVM tests: 9 `ApiClient` (MockWebServer), 6 JSON parsing, 6 `ServerUrl`.

## Decisions and gotchas

- Local UDP is the control path; cloud REST is dead.
- `sample_interval` default is 60 s; set `0` to disable periodic samples.
- History records status changes plus periodic samples; samples do not publish
  SSE events.
- The report is generated locally with an inline SVG; no CDN or internet.
- The daemon exits `98` on bind failure; systemd is configured not to loop.
- `StateDirectory` keeps SQLite out of the repo; the repo contains no database.
- Android test `org.json` needs `org.json:json` on the JVM test classpath
  because `android.jar` only has stubs.
- `ServerUrl.normalize` must reject explicit non-http schemes before adding a
  default scheme, and wrap `URI` syntax errors as `IllegalArgumentException`.
- The browser UI stores the token in `localStorage`; the report URL can carry a
  query token for direct access.
- The main browser page auto-refreshes every 60 s and from SSE updates, but
  skips refreshes while a control or the token field is focused. The report
  page replaces only `#report-body` every 60 s, preserving the date form.
- The browser **Setup** panel covers IR binding/resync guidance, learn mode,
  beep test, codec detection (`custom 95`), codec/sensor storage, and
  calibration. Base↔IR binding remains a physical button sequence and cannot
  be issued over UDP. While learning mode is active, don't use the remote for
  normal control; only press POWER twice when prompted.
- Deployment uses `deploy/install.sh` and `deploy/uninstall.sh` for the
  systemd user service. Uninstall keeps config/history/.venv unless `--purge`
  is passed.
- Do not commit runtime data, local config, logs, or secrets.
- Mutation testing: run `.venv/bin/mutmut run`; results live in the gitignored
  `mutants/` directory. Focus on behavioral survivors, not argparse help text
  or SVG/HTML formatting.
- Do not push commits; the user handles GitHub uploads.
- Do not modify the archived `smart_kit_sdk` repository.

## Restore checklist

1. `cd ~/src/intel_sensor_kit && git status` and review the current commit.
2. Recreate the Python environment:
   `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
   This includes pytest, ruff, and mutmut.
3. Restore `config.local.json` from a private backup (kit hosts/MACs, token,
   `db_path` under `~/.local/state/intel_sensor_kit/`, `http.host: 0.0.0.0`).
4. Install the service:
   `./deploy/install.sh --skip-deps` (or run `./deploy/install.sh` to install
   the Python environment too). This installs the unit, enables lingering, and
   starts the service.
5. Allow the LAN port in UFW (prefer a LAN-scoped rule).
6. Run `.venv/bin/python -m pytest` and the Android Gradle test/build.
7. Verify `curl -H "Authorization: Bearer <token>" http://127.0.0.1:8787/health`
   returns the configured kit count, then open the UI/report.
8. Install the APK on the phone/emulator and confirm live updates.
9. Read `docs/PROTOCOL.md`, `docs/API.md`, and `docs/ARCHITECTURE.md` before
   changing protocol or daemon behavior.

## Credits and provenance

- **Original project:** [`rpgrca/smart_kit_sdk`](https://github.com/rpgrca/smart_kit_sdk)
  — the author's earlier Python exploration of the BGH/Solidmation cloud API
  (2023). It is the starting point and motivation for this local-first rewrite.
- **Cloned reference implementation:** [`firtman/bgh_smart`](https://github.com/firtman/bgh_smart)
  — MIT-licensed Home Assistant integration and local UDP implementation,
  cloned/studied for protocol details. See `THIRD_PARTY_NOTICES.md`.
- **Community:** contributors to the `bgh_smart` issues who documented the
  HPA-4911 linkage, codec, and beep procedures.
- **Interoperability analysis:** the official BGH Smart Control Android app was
  studied to understand the local protocol. No proprietary code or assets are
  included.
- **AI coding agent:** [OpenCode](https://opencode.ai) with DeepSeek V4.1 Flash
  1017 assisted with protocol analysis, implementation, tests, documentation,
  the Android app, and deployment.
- **Device work:** the HPA-4911 kits on the author's home LAN.

## Last known verification

- `systemctl --user is-active intel-sensor-kit.service` → `active`
- `GET /health` → 5 kits
- Phone app → live updates over Wi-Fi, report page rendered in Chrome
- Git HEAD before this handoff commit: `fcf5195 fix: keep daemon SQLite state
  outside the repository`
