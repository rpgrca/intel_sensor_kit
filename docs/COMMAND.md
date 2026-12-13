# Solidmation HPA-4911 protocol and AT command reference

This is a generalized reference for the HPA-4911 / BGH Smart Control Kit. It is
adapted from a local command reference; device-specific identifiers have been
replaced with placeholders. No account credentials or user data are included.

## 1. Hardware and ecosystem

- **Device model:** Solidmation HPA-4911, marketed in Argentina as the BGH Smart
  Control Kit.
- **Architecture:** a wall-plug Wi-Fi AC monitor/base and a battery-powered IR
  emitter module.
- **Wi-Fi SoC:** High-Flying **HF-LPB100 / HF-A11** with Solidmation firmware.
- **Legacy cloud:** the old BGH Smart Control cloud service is no longer the
  control path. Local control uses UDP.
- **Observed discovery shape:** `<IP>,<MAC>,HPA-4911` (example:
  `10.10.100.254,AA:BB:CC:DD:EE:FF,HPA-4911`).

## 2. Ports

| Port / endpoint | Protocol | Purpose |
| --- | --- | --- |
| UDP `48899` | ASCII | HF chipset discovery and AT command interface |
| UDP `20910` | Binary | Local AC control commands |
| UDP `20911` | Binary broadcast | Device status telemetry |
| HTTP `80` `/iweb.html` | HTTP | Embedded HF-LPB100 web interface |
| HTTP `80` `/data_success.html` | HTTP POST | Firmware upload handler |

## 3. UDP 48899 handshake and framing

AT commands over UDP require strict framing, case, and socket persistence:

1. **Use one UDP source socket** for discovery, acknowledgment, and the AT
   command. Do not switch ephemeral source ports.
2. **Discovery:**
   - Payload: `HF-A11ASSISTHREAD` (exact 17 ASCII bytes, no CR/LF).
   - Reply: `<IP>,<MAC>,<ModuleID>`.
3. **Enter AT mode:**
   - Payload: `+ok` (exact lowercase 3 bytes, no CR/LF).
   - Reply: **none**; this is a silent acknowledgment.
   - The module leaves AT mode after a short inactivity timeout.
4. **AT command:**
   - Payload: `AT+<COMMAND>[=<PARAMS>]\r`.
   - Use uppercase `AT+`.
   - Terminate with a single carriage return (`0x0D`). Do not send LF, CRLF,
     or trailing spaces; these commonly produce `+ERR=-1`.

### Reference sequence

```text
HF-A11ASSISTHREAD
+ok
AT+VER\r
AT+WEBU\r
AT+WEBU=user,password\r
AT+Z\r
```

## 4. Error codes

| Error | Meaning | Common cause |
| --- | --- | --- |
| `+ERR=-1` | Invalid command format | Missing CR, LF present, lowercase `at+`, extra whitespace, or AT mode expired |
| `+ERR=-2` | Command not supported | Disabled or stripped in the Solidmation firmware |
| `+ERR=-3` | Invalid parameter | Parameter syntax or range |
| `+ERR=-4` | Operation not permitted | Command not allowed in the current Wi-Fi mode |

## 5. Command catalog

### 5.1 System, diagnostics, and web credentials

| Command | Description | Expected success | Notes |
| --- | --- | --- | --- |
| `AT+H\r` | List AT commands enabled in the build | `+ok=<multi-line list>` | Output can span multiple datagrams; read until timeout |
| `AT+VER\r` | Query firmware version | `+ok=<version>` | Read-only |
| `AT+WEBU\r` | Query `iweb.html` login | `+ok=<username>,<password>` | Can return `+ERR=-2` if disabled |
| `AT+WEBU=<user>,<pass>\r` | Set `iweb.html` login | `+ok` | Reboot with `AT+Z\r`; verify with a follow-up query |
| `AT+Z\r` | Reboot the Wi-Fi module | `+ok` | Drops AP/STA connections |
| `AT+RELD\r` | Restore factory module defaults | `+ok=rebooting...` | **Caution:** may erase Solidmation socket defaults |
| `AT+ENTM\r` | Exit AT mode into transparent data mode | `+ok` | Ends the UDP AT session |
| `AT+E\r` | Toggle command echo | `+ok` | Useful for interactive debugging |

### 5.2 Wi-Fi station (STA)

| Command | Description | Expected success |
| --- | --- | --- |
| `AT+WMODE\r` | Query Wi-Fi mode | `+ok=<AP\|STA\|APSTA>` |
| `AT+WMODE=<mode>\r` | Set Wi-Fi mode | `+ok`; reboot with `AT+Z\r` |
| `AT+WSCAN\r` | Scan 2.4 GHz networks | `+ok=<Ch,SSID,BSSID,Security,Signal>` |
| `AT+WSSSID\r` | Query target SSID | `+ok=<ssid>` |
| `AT+WSSSID=<ssid>\r` | Set target SSID | `+ok` |
| `AT+WSKEY\r` | Query security and key | `+ok=<auth>,<encry>,<key>` |
| `AT+WSKEY=<auth>,<encry>,<key>\r` | Set security and key | `+ok` |
| `AT+WSLK\r` | Query link status | `+ok=<SSID>(<MAC>)` or `Disconnected` |
| `AT+WANN\r` | Query STA IP configuration | `+ok=<DHCP\|static>,<ip>,<mask>,<gw>` |

### 5.3 Access point (AP)

| Command | Description | Expected success |
| --- | --- | --- |
| `AT+WAP\r` | Query AP standard, SSID, channel | `+ok=11BGN,<SSID>,<CH>` |
| `AT+WAP=<mode>,<ssid>,<ch>\r` | Configure AP | `+ok` |
| `AT+WAKEY\r` | Query AP encryption and passphrase | `+ok=<auth>,<encry>,<key>` |
| `AT+WAKEY=<auth>,<encry>,<key>\r` | Configure AP security | `+ok` |
| `AT+LANN\r` | Query AP LAN IP and mask | `+ok=10.10.100.254,255.255.255.0` |

### 5.4 Sockets and OTA

| Command | Description | Expected success |
| --- | --- | --- |
| `AT+NETP\r` | Query primary socket parameters | `+ok=<proto>,<CS>,<port>,<ip>` |
| `AT+SOCKB\r` | Query secondary socket parameters | `+ok=<proto>,<port>,<ip>` |
| `AT+UPURL\r` | Query OTA HTTP URL | `+ok=<url>` |
| `AT+UPFILE\r` | Query OTA firmware filename | `+ok=<filename>` |

## 6. Binary Wi-Fi provisioning (UDP 20910)

The AT commands in section 5 configure the HF-LPB100 Wi-Fi module. The main
MCU has a separate binary protocol and owns the provisioning/AP state. If
`AT+WSSSID` / `AT+WSKEY` / `AT+WMODE=STA` + `AT+Z` leaves the base in AP or
AP+STA with the setup AP still up, the MCU never received the join.

### Join request (command 161, subcommand 3)

Send to `<base>:20910`:

| Offset | Size | Field |
| --- | --- | --- |
| 0 | 1 | Protocol version `0x00` |
| 1 | 6 | Source MAC, zeros from a phone/PC |
| 7 | 6 | Destination MAC (the base MAC from discovery) |
| 13 | 1 | Sequence number (echoed in the ACK) |
| 14 | 1 | Source endpoint `0x00` |
| 15 | 1 | Destination endpoint `0x00` |
| 16 | 1 | Command `0xA1` (161) |
| 17 | 1 | Subcommand `0x03` (join) |
| 18 | 33 | SSID, UTF-8, null-padded |
| 51 | 1 | Security: `0` open, `3` WPA2 |
| 52 | 1 | Encryption: `0` none, `3` TKIP, `4` AES |
| 53 | 33 | Password, UTF-8, null-padded |

Total 86 bytes. Subcommand 5 (scan) reports the same security/encryption
codes; for a WPA2/AES network use `3,4`.

The MCU replies with a 17-byte ACK: `byte 13` = sequence, `byte 16` = `0x80`.
The ACK is local; no cloud response is involved. The join reboots the Wi-Fi
module and resets the AC state, so the setup AP disappears and the phone must
reconnect to the home Wi-Fi.

### Scan request (command 161, subcommand 5)

17-byte header (command 161) + `0x05`. Each visible network is a 54-byte
datagram: header (17) + subcommand `0x06` + SSID (32) + security (1) +
encryption (1) + RSSI (1). The scan ends with the same 17-byte `0x80` ACK.

### Tools

- Android **Base → Wi-Fi setup** tab: scan, select, join, ACK display.
- `hpa4911_config.py --ip <base> join <ssid> <password> --security 3 --encryption 4`
- The legacy official app uses the same subcommands. Its later "store on
  cloud" step is account registration/remote-access verification, not
  credential validation.

## 7. Field notes from HPA-4911 testing

- Latest published base image: `HPA-4911-WEB.bin`, version `1.0.0.17`.
- The tested unit's cloud notification IP was `54.94.173.66`; it can be read or
  changed with the binary join protocol (subcommands 7/8), without patching
  firmware.
- `AT+WEBU` query worked on the tested firmware and returned the web login.
  Some `AT+WEBU=...` attempts returned `+ERR=-1` even though the change applied.
  Always verify with a second `AT+WEBU\r`, then `AT+Z\r` to reboot.
- `AT+WEBVER` was not enabled on the tested build. Use `AT+H\r` and `AT+VER\r`
  to probe the enabled command set.
- AT mode has a short timeout. If a command returns `+ERR=-1`, repeat the
  discovery and `+ok` handshake, or power-cycle the module if it remains stuck.
- UDP does not guarantee delivery or ordering. Replies may arrive late, be
  missed, or be affected by other commands; do not assume a one-to-one reply.
- The embedded web page may be accessible without Basic auth in AP mode on some
  revisions. Do not leave the base AP exposed longer than necessary.
- `AT+RELD` is destructive to the module configuration; avoid it unless a full
  reconfiguration is intended.
- The module can be in AP+STA while the MCU is unprovisioned: `AT+WMODE`
  reports AP, `AT+WSLK` reports Disconnected, but the base is reachable on the
  LAN and `AT+PING=8.8.8.8` returns `+ok=Success`. `AT+WSCAN` returns nothing
  in AP mode, while a healthy STA base's `AT+WSCAN` sees the setup AP. This is
  not a cloud problem; send the binary join (section 6).
- The legacy cloud notification IP `54.94.173.66` was unreachable from the LAN
  during testing (no ICMP, TCP 80/8899 closed). The official app's
  `StoreOnCloud` / `GetDeviceVersion` phase cannot complete, but local join and
  UDP control are unaffected.

## 8. Verification status and golden tests

The commands actually exercised against the unit are recorded in
`tests/golden/hf_lpb100_at.json`. Each exchange stores the wire command (for
example `AT+WMODE\r`), the sanitized reply datagrams, and a `status`
(`verified`, or documented-only). `tests/test_at_golden.py` replays the fixture
through `GoldenAtTransport`; the daemon endpoint `POST /kits/{name}/at` and the
CLI use the same `UdpAtTransport`.

Verified against the unit on 2026-12-12:

```text
HF-A11ASSISTHREAD, +ok (+ERR=-1 artifact)
AT+WMODE, AT+WSLK, AT+WSLQ, AT+WANN, AT+WAP, AT+WAKEY, AT+LANN
AT+NETP, AT+SOCKB, AT+TCPLK, AT+WSDNS, AT+TCPTO
AT+MDCH, AT+SMTLKST, AT+WALKIND, AT+NTPSER
AT+LVER, AT+PING=8.8.8.8, AT+PING=54.94.173.66 (timeout)
AT+WSSSID, AT+WSKEY (redacted), AT+WEBSWITCH, AT+H, AT+WSCAN
```

Documented from `AT+H` but not exercised: `AT+ASWD`, `AT+E`, `AT+MSLP`,
`AT+TCPDIS`, `AT+RECV`, `AT+SEND`, `AT+WEBVER`, `AT+WADMN`, `AT+PLANG`,
`AT+UPST`, `AT+UPWEB`, `AT+UPCFG`, `AT+UPAUTO`, `AT+LOGSW`, `AT+LOGPORT`,
`AT+TCPLKB`, `AT+TCPTOB`, `AT+TCPDISB`, `AT+RCVB`, `AT+SNDB`, `AT+SLPEN`,
`AT+RLDEN`, `AT+UART`, `AT+UDPLCPT`, `AT+NDBGL`, `AT+WPSBTNEN`, `AT+WADHCP`,
`AT+WIFI=UP/DOWN`, `AT+SMD5`, `AT+MID`, `AT+VER`, `AT+Z`, `AT+ENTM`.
`AT+RELD` is destructive and was not run.

Run the client against the base:

```bash
.venv/bin/python -m intel_sensor_kit.firmware at --host 192.168.100.10 AT+WMODE
.venv/bin/python -m intel_sensor_kit.firmware at \
  --host 192.168.100.10 --collect-all --timeout 4 AT+H
```

The fixture replaces dynamic/sensitive values with `<IP>`, `<MAC>`, `<BSSID>`,
`<SSID>`, `<KEY>`, `<USER>`, and `<PASSWORD>`. The golden test fails if a real
MAC, Wi-Fi key, or web login slips into the fixture.

## 9. Related

- [CLOUD_LOGS.md](CLOUD_LOGS.md) — plaintext cloud telemetry, sender MAC
  attribution, daemon persistence, API, and web Logs panel.
- [FIRMWARE_ANALYSIS.md](FIRMWARE_ANALYSIS.md) — source language, framework,
  and image layout.
- [PROTOCOL.md](PROTOCOL.md) — packet formats and command IDs.
