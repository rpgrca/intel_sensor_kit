# Firmware and recovery tools

This page covers the **base/Wi-Fi unit** of the HPA-4911 kit, not the battery IR
blaster. It is deliberately separate from the daemon: flashing and changing the
module configuration are risky, so every mutating command is a dry run unless
`--yes` is supplied.

Use it only on hardware you own. Keep the base powered from a stable source
during an upload and do not interrupt it.

Related analysis:

- [FIRMWARE_ANALYSIS.md](FIRMWARE_ANALYSIS.md) — image layout, C/ARMv7-M
  source language, High-Flying HSF V1.50, lwIP, and app modules.
- [CLOUD_LOGS.md](CLOUD_LOGS.md) — plaintext cloud telemetry on UDP 20911,
  sender MAC attribution, daemon persistence, API, and web Logs panel.

```bash
cd ~/src/intel_sensor_kit
.venv/bin/python -m intel_sensor_kit.firmware --help
```

If the package is installed editable, the same commands are available as:

```bash
.venv/bin/hpa4911-firmware --help
```

## Android app

The Android app has a **Base** action with two tabs for a phone that is
connected directly to the base AP:

- **Wi-Fi setup** discovers the base MAC, scans 2.4 GHz networks (binary join
  subcommand 5), and sends the binary join subcommand 3 with the
  SSID/security/encryption/password. It waits for the MCU's 17-byte `0x80`
  acknowledgement. This is the step that finishes provisioning; `AT+WSSSID` /
  `AT+WSKEY` / `AT+WMODE` only configure the Wi-Fi module and can leave the
  base in AP or AP+STA with the setup AP and green blink still active. After a
  successful join the AP disappears, so reconnect the phone to the home Wi-Fi.
  The same tab also works against the base's LAN address (for example
  `192.168.100.10`) once it is on the home network.
- **Advanced → Retrieve / Set on base** use `AT+WEBU` over UDP 48899, with an
  editable AT port.
- **Advanced → Reset default** requests `admin/admin`.
- **Advanced → AT console** sends arbitrary commands with UDP/TCP,
  CR/CRLF/none, and an optional broadcast target. Broadcast is off by default;
  turn it on only when you intentionally want every base to answer. The app
  performs the short `HF-A11ASSISTHREAD` → `+ok` handshake on the same UDP
  socket and **reads and discards the `+ok` reply** (often `+ERR=-1` on this
  firmware) so it cannot shift the next command's response. `AT+H` is collected
  until quiet. Because it is UDP, replies can still arrive late, be missed, or
  be affected by other commands; the console shows each reply as observed.
  Synthetic comments are shown as italic `// ...` lines. `AT+WEBU` query worked
  on the tested unit; `AT+WEBU=` changes are followed by a query to verify, then
  `AT+Z` to reboot.
- **Advanced → Open iweb.html** uses an in-app WebView with HTTP Basic auth.
- **Advanced → Download official** fetches `HPA-4911-WEB.bin`; **Choose .bin**
  loads a local image; **Flash firmware** uploads it to `/data_success.html`.

The daemon connection is not used by these tools. The phone must be on the
base's AP network for AP-mode recovery (the Wi-Fi tab and AT console also work
over the base's LAN address). The same warning applies: verify the image and
do not interrupt power.

## AT command client

The same discovery → `+ok` → command sequence is available from Python:

```bash
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 10.10.100.254 AT+WMODE
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 192.168.100.10 --collect-all --timeout 4 AT+H
```

`POST /kits/{name}/at` exposes it through the daemon API with Swagger
examples. The client discards the `+ok` reply (often `+ERR=-1`), filters
replies by source, and collects `AT+H`/`AT+WSCAN` until quiet.

Golden command/reply fixtures are in `tests/golden/hf_lpb100_at.json`;
`tests/test_at_golden.py` replays them and checks the fixture is sanitized.
See `docs/COMMAND.md` section 8 for the commands that were actually verified
against the unit.

## 1. Access `iweb.html`

The module's HTTP server uses Basic auth in normal LAN/STA mode:

```text
WWW-Authenticate: Basic realm="USER LOGIN"
```

Try the credentials you have first:

```bash
.venv/bin/python -m intel_sensor_kit.firmware web \
  --host 192.168.100.6 \
  --user admin --password '...' \
  --out /tmp/iweb.html
```

The stock `admin/admin`, `admin/12345678`, empty password, and
`admin/Lumlink@100` were rejected by the tested units. The credentials are
stored in the HF-LPB100 module and are separate from the Solidmation account
and API token.

### AP/setup mode

The official app uploads firmware without an `Authorization` header, so the
practical path is the module's AP/setup mode:

1. Put one base into its pairing/AP mode with its link button.
2. Connect a computer or phone to:
   `HF-LPB100-AP` / `12345678`.
3. Try:

```bash
.venv/bin/python -m intel_sensor_kit.firmware web --ap --out /tmp/iweb.html
# or directly:
# http://10.10.100.100/iweb.html
# http://10.10.100.254/iweb.html
```

The SSID, key, and addresses are from strings in the vendor firmware; confirm
them against the label/manual for your revision.

### Read or reset the web login

In AP mode the module exposes an AT command interface over UDP 48899:

```bash
# read the current username/password
.venv/bin/python -m intel_sensor_kit.firmware at-webu --host 10.10.100.100

# change it (dry run)
.venv/bin/python -m intel_sensor_kit.firmware at-webu \
  --host 10.10.100.100 --set-user admin --set-password admin

# apply, then read back
.venv/bin/python -m intel_sensor_kit.firmware at-webu \
  --host 10.10.100.100 --set-user admin --set-password admin --yes
```

`AT+WEBU` is the module's get/set command for the web login. The sequence is:

```text
HF-A11ASSISTHREAD        # discovery, no CR/LF
+ok                      # silent handshake, no CR/LF, same UDP socket
AT+WEBU\r                # query, CR only
AT+WEBU=user,pass\r      # set, then AT+Z\r to reboot
```

The command timeout is short; all packets must use the same UDP source socket.
A full catalog is in [COMMAND.md](COMMAND.md). On the tested HPA-4911,
`AT+WEBU` query returned the login successfully. Some `AT+WEBU=...` attempts
returned `+ERR=-1` even when the change applied, so verify with a follow-up
`AT+WEBU` and reboot with `AT+Z`. `AT+H` and `AT+VER` can verify which commands
the build exposes. Do not use `AT+RELD` casually; it may erase the Solidmation
socket configuration.

## 2. Firmware download, flash, and rollback

Solidmation still publishes the catalog and images:

```text
http://downloads.solidmation.com/FirmwareCatalog.txt
http://downloads.solidmation.com/Firmware.SmartControl.zip
http://downloads.solidmation.com/HPA-4911-WEB.bin
```

List the catalog or cache the current image:

```bash
.venv/bin/python -m intel_sensor_kit.firmware catalog
.venv/bin/python -m intel_sensor_kit.firmware catalog \
  --download HPA-4911 --dir ~/.cache/intel-sensor-kit/firmware
```

As of the last check, `HPA-4911-WEB.bin` is version `1.0.0.17` and all tested
kits already reported `1.0.0.17`. Keeping that file is the rollback image.

### Flash

Always run the dry run first:

```bash
.venv/bin/python -m intel_sensor_kit.firmware flash \
  --host 192.168.100.6 \
  --file ~/.cache/intel-sensor-kit/firmware/HPA-4911-WEB.bin
```

That prints the target, model, version, size, and SHA-256 without sending
anything. Then upload:

```bash
.venv/bin/python -m intel_sensor_kit.firmware flash \
  --host 192.168.100.6 \
  --file ~/.cache/intel-sensor-kit/firmware/HPA-4911-WEB.bin \
  --user admin --password '...' \
  --yes
```

In AP mode omit the credentials:

```bash
.venv/bin/python -m intel_sensor_kit.firmware flash --ap --yes
```

The upload is a `multipart/form-data` POST to
`http://<base-ip>/data_success.html` with `CMD=SW_UPLOAD` and the file in the
`files` field. The module may reboot before it sends a response; the tool treats
a connection close after the body as “upload sent” but still tells you to verify
the resulting firmware version.

Verify the base and its enumerated components:

```bash
.venv/bin/python -m intel_sensor_kit.firmware version \
  --host 192.168.100.6 --mac ac:cf:23:77:e6:5e
```

Example from the tested units:

```text
model: HPA-4911
firmware: 1.0.0.17
  HPA-4911: 1.0.0.17
  HPA-4911-BLE: 1.0.0.4
  HPA-4910: 1.0.0.7
  HPA-4910-BIOS: 1.5
```

If a wrong image was selected, the tool refuses when the embedded
`SM_APPVERSION` model does not match. `--force` exists for emergencies, not for
normal use.

## 3. Cloud notification endpoint

The base's current cloud notification IP is readable and writable over the
normal local UDP protocol (join subcommands 7 and 8). No firmware patch is
needed for this part.

```bash
# read-only
.venv/bin/python -m intel_sensor_kit.firmware cloud-get \
  --host 192.168.100.6 --mac ac:cf:23:77:e6:5e

# dry run, prints the rollback address
.venv/bin/python -m intel_sensor_kit.firmware cloud-set \
  --host 192.168.100.6 --mac ac:cf:23:77:e6:5e \
  --cloud-ip 192.168.100.7

# apply
.venv/bin/python -m intel_sensor_kit.firmware cloud-set \
  --host 192.168.100.6 --mac ac:cf:23:77:e6:5e \
  --cloud-ip 192.168.100.7 --yes
```

The tested units currently point at `54.94.173.66`. Changing the address does
not change the local UDP control path; it redirects the base's cloud
notifications to the new address. Use the rollback line printed by the command.

To observe what the base sends after redirection:

```bash
.venv/bin/python -m intel_sensor_kit.firmware cloud-listen \
  --port 20910 --port 20911 \
  --out /tmp/hpa4911-cloud.jsonl
```

Stop `intel-sensor-kit` first if you need to bind 20911; otherwise 20910 is
usually free. The capture records source, port, size, command/subcommand, and
the raw hex packet. The exact cloud port has not been confirmed, so capture both
ports initially.

## 4. Analyse and disassemble

```bash
.venv/bin/python -m intel_sensor_kit.firmware analyze \
  --file ~/.cache/intel-sensor-kit/firmware/HPA-4911-WEB.bin \
  --extract-web /tmp/hpa4911-web
```

The report includes the model/version marker, SHA-256, embedded URLs, IPv4
addresses, interesting strings, and extracted HTML pages. It already reveals:

- the HF-LPB100 module strings and AP defaults;
- `/iweb.html`, `/data_success.html`, `SW_UPLOAD`, `WEB_UPLOAD`;
- `AT+UPURL=http://downloads.solidmation.com/,`;
- the current cloud address `54.94.173.66`;
- embedded web UI pages.

For disassembly, the tool uses `arm-none-eabi-objdump`, a versioned
`llvm-objdump`/`llvm-objcopy`, or `radare2` when available:

```bash
.venv/bin/python -m intel_sensor_kit.firmware disassemble \
  --file HPA-4911-WEB.bin --base 0xC8 --count 200
```

The image is little-endian ARM/Thumb. Ghidra can import it as raw
“ARM Cortex” little-endian, base `0x0`; start around file offset `0xC8` for the
Thumb code path. This is a study aid, not a supported firmware modification
workflow.

## Safety notes

- Only use the matching model image: `HPA-4911-WEB.bin` for HPA-4911.
- Keep a copy of the downloaded image and its SHA-256.
- Do not flash over a flaky Wi-Fi link; use AP mode for recovery.
- A power loss during an upload can brick the base.
- Changing the cloud IP is reversible, but verify the rollback address first.
- The vendor image is the application update; a full flash dump would require
  reading the module's NOR flash with an external programmer.
