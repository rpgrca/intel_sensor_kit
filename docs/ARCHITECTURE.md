# Architecture: local-first control, Android app, and cloud relay

## Goals

- Control HPA-4911 kits without the vendor cloud or Home Assistant.
- Keep working when the internet is down.
- Provide a phone app that works on the home LAN.
- Optionally provide remote access without exposing the home network.
- Keep the protocol implementation small, testable, and reusable.

## Non-goals

- Reimplementing the entire Solidmation cloud (billing, firmware, scenes, etc.).
- Exposing raw UDP to the internet.
- Requiring a cloud account for local control.

## Components

```text
┌──────────────┐      UDP 20910/20911      ┌──────────────┐
│  HPA-4911    │ ◄───────────────────────► │  Home agent  │
│  WiFi base   │                           │  (Pi/NAS)    │
└──────────────┘                           └──────┬───────┘
                                                  │ local REST/WebSocket
                                                  ▼
                                           ┌──────────────┐
                                           │ Android app  │
                                           └──────┬───────┘
                                                  │ HTTPS/WSS (optional)
                                                  ▼
                                           ┌──────────────┐
                                           │ Cloud relay  │
                                           └──────────────┘
```

### 1. Protocol library

Pure packet builders/parsers plus a synchronous client and a multi-kit agent
over an injectable transport. This repository currently contains this layer:

- `protocol.py` — headers, commands, status parsing, IR status, enumeration.
- `codecs.py` — codec names and non-toggle set.
- `client.py` — one-kit client, discovery, learning/beep helpers.
- `agent.py` — multi-kit state machine: subscription renewal, polling fallback,
  offline detection, dispatch by MAC/host, control helpers.
- `transport.py` — UDP transport abstraction.

The library is unit-tested with a fake transport; tests never open sockets.

### 2. CLI

A thin wrapper over the library: discovery, status, control, IR status,
learning/beep, codec setup. This is the first user-facing deliverable and the
tool used to fix or re-learn a kit.

### 3. Home agent

Always-on service on a Raspberry Pi, NAS, or mini-PC:

- owns UDP 20910/20911,
- keeps subscriptions alive and polls as a fallback,
- enumerates kits for model/firmware and queries IR status on startup,
- caches state for all kits,
- exposes a token-protected local REST/SSE API,
- stores periodic and change-based history in SQLite,
- serves self-contained HTML history reports,
- reconnects after network changes.

The agent avoids Android's background-network and broadcast restrictions and
gives the phone a stable API.

### 4. Android app

Kotlin + Jetpack Compose. Talks to the home agent over the LAN. Screens:

- room/kit list with current state,
- power, mode, fan, setpoint, ambient temperature,
- schedules/timers implemented by the agent,
- history graphs,
- a hidden technician screen for codec learning, beep/positioning, sensor type,
  and ambient offset.

Direct phone-to-kit UDP is possible on the same WiFi, but should be a fallback:
Android restricts background networking and broadcast reception, and the phone
sleeps.

### 5. Cloud relay (optional)

The home agent opens an **outbound** WebSocket/MQTT connection to a small cloud
service. The phone talks HTTPS/WSS to the cloud. The cloud:

- authenticates users,
- pairs phones with homes,
- relays commands and state,
- optionally stores history and sends push notifications.

The cloud does **not** need to understand the BGH protocol; it only relays
messages. This avoids port forwarding and keeps the protocol logic at home.

A simpler alternative is a VPN (Tailscale/WireGuard): the phone joins the home
network and uses the same local agent API. Less code, very secure, but less
consumer-friendly than a cloud app.

## Security model

- Local UDP has no authentication. Never expose it to the internet.
- The local agent API requires a token even on the LAN.
- Cloud: TLS, per-user accounts, device pairing, token rotation, rate limiting,
  audit logging.
- Commands are authorized per home/kit; no raw UDP relay.
- Local control must continue if the cloud is unavailable.

## Deployment

| Component | Suggested host |
|---|---|
| Home agent | Raspberry Pi, NAS, or mini-PC on the same LAN |
| Cloud relay | Small VPS or serverless WebSocket service |
| Android app | Phone on the LAN or remote via relay/VPN |
| History | SQLite on the agent (optionally replicated) |

The agent must be on the same L2 network as the kits for UDP broadcast/status
reception. If the kits are on a separate VLAN, add routing or move the agent.

## Roadmap

1. Protocol library + agent state layer (implemented; fully unit-tested).
2. CLI commands over the library (implemented; unit-tested).
3. Home agent daemon with local REST, SSE streaming, and SQLite history (implemented; WebSocket optional).
4. Android app using the agent API.
5. Remote access: VPN first, then cloud relay.
6. Optional: schedules, notifications, MQTT bridge, external energy meter.

## Energy metering

The local protocol does not expose power. The outlet sensor in the base is used
for toggle-codec state detection, not metering. Use an external metering smart
plug if energy data is required.

## Related documents

- [Protocol reference](PROTOCOL.md)
- [Session handoff notes](../AGENT.md)
- [README](../README.md)
