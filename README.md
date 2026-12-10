# intel_sensor_kit

Local-first control for **BGH Smart Control Kit (HPA-4911)** air conditioners.

No vendor cloud. No Home Assistant. The goal is a small, well-documented
protocol library, a CLI, and eventually a home agent, Android app, and optional
cloud relay.

> **Status:** early development. The local UDP protocol has been validated
> against real HPA-4911 hardware. The reusable library and CLI are next.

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
| IR unit | Battery-powered satellite that talks to the base over BLE and emits IR to the air conditioner. It also measures ambient temperature. |

The protocol is implemented by the WiFi base. The IR unit is transparent to the
network.

## What works today

The protocol has been validated on real hardware for:

- discovery by unicast enumeration,
- subscription and status reception,
- polling,
- status parsing (mode, fan, flags, ambient temperature, setpoint, timers),
- IR unit status (RSSI, battery, IR MAC),
- setpoint and power control,
- learning-mode beep test for positioning the IR unit,
- codec learning and storage,
- a multi-kit agent state layer with subscription renewal, polling fallback,
  offline detection, and control helpers.

## Components

1. **Python library** — protocol, client, and agent core (implemented).
2. **CLI** — discover, status, control, IR status, beep/learning, codec setup
   (next).
3. **Home agent** — the state layer is implemented; the always-on
   REST/WebSocket service is next.
4. **Android app** — local-first control through the home agent (planned).
5. **Optional cloud relay** — outbound-only connection from the home agent so
   the app works outside the house without port forwarding (planned).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the proposed design.

## Quick start

The library is not implemented yet. Once it is:

```bash
python -m intel_sensor_kit discover
python -m intel_sensor_kit status --host 192.168.1.50
python -m intel_sensor_kit control --host 192.168.1.50 --mode cool --temp 24
```

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/python -m ruff check src tests
```

Tests use a fake transport and never touch real hardware. The protocol and
client layers are covered by unit tests; integration tests against a real kit
will be added separately.

## Protocol documentation

- [Protocol reference](docs/PROTOCOL.md)
- [Architecture](docs/ARCHITECTURE.md)

## Safety and security

- The local UDP protocol has **no authentication**. Keep it on a trusted LAN.
- Do not expose UDP ports 20910/20911 to the internet.
- Learning mode changes the IR configuration. Always exit it with
  `custom 90 [0]` when finished.
- The codec must match the air conditioner. Relearn from the original remote
  when in doubt.

## Credits

This project builds on the reverse-engineering work of the community:

- [firtman/bgh_smart](https://github.com/firtman/bgh_smart) — MIT-licensed Home
  Assistant integration and the original local UDP implementation.
- The contributors to the `bgh_smart` issues who documented the HPA-4911
  linkage, codec, and beep procedures.
- Interoperability analysis of the official BGH Smart Control Android app,
  used only to understand the local protocol.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for details.

## License

MIT. See [LICENSE](LICENSE).
