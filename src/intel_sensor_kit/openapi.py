"""OpenAPI 3 spec and Swagger UI page for the daemon API."""

from __future__ import annotations

import json
from typing import Any

NAME_PARAMETER: dict[str, Any] = {
    "name": "name",
    "in": "path",
    "required": True,
    "schema": {"type": "string"},
}

ERROR_RESPONSE = {
    "description": "Error",
    "content": {
        "application/json": {
            "schema": {"$ref": "#/components/schemas/Error"}
        }
    },
}


def json_response(schema: object, description: str = "OK") -> dict[str, Any]:
    return {
        "description": description,
        "content": {"application/json": {"schema": schema}},
    }


OK_RESPONSE = json_response(
    {"type": "object", "properties": {"ok": {"type": "boolean"}}}
)

SCHEMAS: dict[str, Any] = {
    "Error": {
        "type": "object",
        "required": ["error"],
        "properties": {"error": {"type": "string"}},
    },
    "ResyncResponse": {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "subscribe": {"type": "boolean"},
            "enumerate": {"type": "boolean"},
            "poll": {"type": "boolean"},
        },
    },
    "AtCommandRequest": {
        "type": "object",
        "required": ["command"],
        "properties": {
            "command": {
                "type": "string",
                "description": (
                    "One AT command, without CR/LF. Examples: AT+WMODE, "
                    "AT+WSLK, AT+WANN, AT+H, AT+WSCAN, AT+PING=8.8.8.8."
                ),
                "example": "AT+WMODE",
            },
            "terminator": {
                "type": "string",
                "enum": ["CR", "CRLF", "NONE"],
                "default": "CR",
                "description": "Use CR for real AT commands; NONE for discovery/+ok.",
            },
            "collect_all": {
                "type": "boolean",
                "nullable": True,
                "description": (
                    "Read until quiet instead of returning the first datagram. "
                    "Defaults to true for AT+H and AT+WSCAN."
                ),
            },
            "handshake": {
                "type": "boolean",
                "default": True,
                "description": "Send +ok and discard its reply before the command.",
            },
            "redact": {
                "type": "boolean",
                "default": True,
                "description": (
                    "Mask the key in AT+WSKEY replies and the login in AT+WEBU "
                    "replies. Set false only for local debugging."
                ),
            },
            "timeout": {
                "type": "number",
                "default": 1.5,
                "minimum": 0.1,
                "maximum": 10.0,
                "description": "Seconds to wait for the command reply.",
            },
        },
    },
    "AtReply": {
        "type": "object",
        "properties": {
            "source": {"type": "string"},
            "text": {"type": "string"},
            "hex": {
                "type": "string",
                "nullable": True,
                "description": "Raw datagram bytes; omitted for redacted replies.",
            },
        },
    },
    "AtCommandResponse": {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "kit": {"type": "string"},
            "host": {"type": "string"},
            "command": {"type": "string"},
            "wire": {"type": "string"},
            "handshake": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Replies to +ok, usually +ERR=-1; discarded.",
            },
            "replies": {
                "type": "array",
                "items": {"$ref": "#/components/schemas/AtReply"},
            },
            "text": {"type": "string"},
            "redacted": {"type": "boolean"},
        },
    },
    "CloudLog": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "timestamp": {"type": "number"},
            "kit": {"type": "string", "nullable": True},
            "source_ip": {"type": "string"},
            "source_mac": {"type": "string"},
            "command": {"type": "integer"},
            "subcommand": {"type": "integer", "nullable": True},
            "kind": {
                "type": "string",
                "enum": ["debug", "key_request", "time_sync"],
            },
            "text": {"type": "string", "nullable": True},
            "hex": {"type": "string"},
        },
    },
    "LogsResponse": {
        "type": "object",
        "properties": {
            "logs": {
                "type": "array",
                "items": {"$ref": "#/components/schemas/CloudLog"},
            }
        },
    },
    "Status": {
        "type": "object",
        "properties": {
            "mode": {"type": "string"},
            "mode_raw": {"type": "integer"},
            "fan": {"type": "string"},
            "fan_raw": {"type": "integer"},
            "flags": {"type": "integer"},
            "is_on": {"type": "boolean"},
            "measured_temperature": {"type": "number"},
            "target_temperature": {"type": "number"},
            "timer_on_minutes": {"type": "integer"},
            "timer_off_minutes": {"type": "integer"},
        },
    },
    "IRStatus": {
        "type": "object",
        "properties": {
            "rssi": {"type": "integer"},
            "battery": {"type": "integer"},
            "ir_mac": {"type": "string", "nullable": True},
            "present": {"type": "boolean"},
            "low_battery": {"type": "boolean"},
            "age_seconds": {"type": "number", "nullable": True},
        },
    },
    "KitState": {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "host": {"type": "string"},
            "mac": {"type": "string"},
            "model": {"type": "string", "nullable": True},
            "firmware": {"type": "string", "nullable": True},
            "online": {"type": "boolean"},
            "last_seen": {"type": "number", "nullable": True},
            "last_subscribe": {"type": "number", "nullable": True},
            "last_poll": {"type": "number", "nullable": True},
            "failures": {"type": "integer"},
            "last_error": {"type": "string", "nullable": True},
            "status": {
                "nullable": True,
                "allOf": [{"$ref": "#/components/schemas/Status"}],
            },
            "ir": {
                "nullable": True,
                "allOf": [{"$ref": "#/components/schemas/IRStatus"}],
            },
            "learn_mode": {"type": "boolean"},
            "detected_codec": {"type": "integer", "nullable": True},
            "configured_codec": {"type": "integer", "nullable": True},
            "configured_sensor": {"type": "integer", "nullable": True},
        },
    },
    "ModeRequest": {
        "type": "object",
        "required": ["mode"],
        "properties": {
            "mode": {
                "oneOf": [
                    {
                        "type": "string",
                        "enum": ["off", "cool", "heat", "dry", "fan", "auto"],
                    },
                    {"type": "integer", "enum": [0, 1, 2, 3, 4, 254]},
                ]
            },
            "fan": {
                "oneOf": [
                    {
                        "type": "string",
                        "enum": ["low", "medium", "high", "auto"],
                    },
                    {"type": "integer", "enum": [1, 2, 3, 255]},
                ]
            },
            "flags": {"type": "integer", "minimum": 0, "maximum": 255},
            "temperature": {"type": "number"},
        },
    },
    "TemperatureRequest": {
        "type": "object",
        "required": ["temperature"],
        "properties": {"temperature": {"type": "number"}},
    },
    "FanRequest": {
        "type": "object",
        "required": ["fan"],
        "properties": {
            "fan": {
                "oneOf": [
                    {
                        "type": "string",
                        "enum": ["low", "medium", "high", "auto"],
                    },
                    {"type": "integer", "enum": [1, 2, 3, 255]},
                ]
            }
        },
    },
    "LearnRequest": {
        "type": "object",
        "required": ["enabled"],
        "properties": {"enabled": {"type": "boolean"}},
    },
    "CodecRequest": {
        "type": "object",
        "required": ["codec"],
        "properties": {
            "codec": {"type": "integer", "minimum": 0, "maximum": 255},
            "sensor": {"type": "integer", "minimum": 0, "maximum": 255},
        },
    },
    "HistoryRecord": {
        "type": "object",
        "properties": {
            "timestamp": {"type": "number"},
            "kit": {"type": "string"},
            "online": {"type": "boolean"},
            "mode": {"type": "string"},
            "mode_raw": {"type": "integer"},
            "fan": {"type": "string"},
            "fan_raw": {"type": "integer"},
            "flags": {"type": "integer"},
            "measured_temperature": {"type": "number"},
            "target_temperature": {"type": "number"},
            "timer_on_minutes": {"type": "integer"},
            "timer_off_minutes": {"type": "integer"},
        },
    },
    "HistoryResponse": {
        "type": "object",
        "properties": {
            "history": {
                "type": "array",
                "items": {"$ref": "#/components/schemas/HistoryRecord"},
            }
        },
    },
}

PATHS: dict[str, Any] = {
    "/health": {
        "get": {
            "summary": "Health check",
            "security": [],
            "responses": {
                "200": json_response(
                    {
                        "type": "object",
                        "properties": {
                            "ok": {"type": "boolean"},
                            "kits": {"type": "integer"},
                        },
                    }
                )
            },
        }
    },
    "/kits": {
        "get": {
            "summary": "List kit states",
            "responses": {
                "200": json_response(
                    {
                        "type": "object",
                        "properties": {
                            "kits": {
                                "type": "array",
                                "items": {"$ref": "#/components/schemas/KitState"},
                            }
                        },
                    }
                )
            },
        }
    },
    "/kits/{name}": {
        "get": {
            "summary": "Get one kit state",
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": json_response({"$ref": "#/components/schemas/KitState"}),
                "404": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/on": {
        "post": {
            "summary": "Turn a kit on in cool mode",
            "parameters": [NAME_PARAMETER],
            "responses": {"200": OK_RESPONSE, "500": ERROR_RESPONSE},
        }
    },
    "/kits/{name}/off": {
        "post": {
            "summary": "Turn a kit off",
            "parameters": [NAME_PARAMETER],
            "responses": {"200": OK_RESPONSE, "500": ERROR_RESPONSE},
        }
    },
    "/kits/{name}/resync": {
        "post": {
            "summary": "Resync a kit",
            "description": (
                "Send subscribe, enumeration, and status-poll packets, "
                "refreshing the kit state and firmware/model information."
            ),
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": json_response({"$ref": "#/components/schemas/ResyncResponse"}),
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/at": {
        "post": {
            "summary": "Send one HF-LPB100 AT command",
            "description": (
                "Advanced/recovery endpoint. Sends HF-A11ASSISTHREAD, then "
                "+ok, then the requested AT command on one UDP socket to the "
                "kit's configured host (port 48899). The +ok reply is read "
                "and discarded (often +ERR=-1) so it cannot be mistaken for "
                "the command reply. Use CR for real commands; AT+H and "
                "AT+WSCAN span multiple datagrams, so they default to "
                "collect_all=true. The daemon host must be able to reach the "
                "base on its LAN address or the base AP."
            ),
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "$ref": "#/components/schemas/AtCommandRequest"
                        },
                        "examples": {
                            "wmode": {
                                "summary": "Query Wi-Fi mode",
                                "value": {"command": "AT+WMODE"},
                            },
                            "at_h": {
                                "summary": "List every enabled AT command",
                                "value": {
                                    "command": "AT+H",
                                    "collect_all": True,
                                    "timeout": 4.0,
                                },
                            },
                            "scan": {
                                "summary": "Scan 2.4 GHz networks (STA mode)",
                                "value": {
                                    "command": "AT+WSCAN",
                                    "collect_all": True,
                                    "timeout": 6.0,
                                },
                            },
                            "ping": {
                                "summary": "Check internet reachability",
                                "value": {
                                    "command": "AT+PING=8.8.8.8",
                                    "timeout": 3.0,
                                },
                            },
                            "wskey_redacted": {
                                "summary": "Read the stored Wi-Fi key (redacted)",
                                "value": {
                                    "command": "AT+WSKEY",
                                    "redact": True,
                                },
                            },
                        },
                    }
                },
            },
            "responses": {
                "200": {
                    "description": "AT reply",
                    "content": {
                        "application/json": {
                            "schema": {
                                "$ref": "#/components/schemas/AtCommandResponse"
                            },
                            "examples": {
                                "wmode": {
                                    "summary": "AP or STA mode",
                                    "value": {
                                        "ok": True,
                                        "kit": "downstairs-office",
                                        "host": "192.168.100.10",
                                        "command": "AT+WMODE",
                                        "wire": "AT+WMODE\r",
                                        "handshake": ["+ERR=-1"],
                                        "replies": [
                                            {
                                                "source": "192.168.100.10",
                                                "text": "+ok=STA",
                                                "hex": "2b6f6b3d5354410d0a0d0a",
                                            }
                                        ],
                                        "text": "+ok=STA",
                                        "redacted": False,
                                    },
                                },
                                "at_h": {
                                    "summary": "Collected help output",
                                    "value": {
                                        "ok": True,
                                        "kit": "downstairs-office",
                                        "host": "192.168.100.10",
                                        "command": "AT+H",
                                        "wire": "AT+H\r",
                                        "handshake": ["+ERR=-1"],
                                        "replies": [
                                            {
                                                "source": "192.168.100.10",
                                                "text": '   AT+: NoNE command, reply "+ok".',
                                                "hex": "20202041542b3a204e6f4e4520636f6d6d616e642c207265706c7920222b6f6b222e0d0a",
                                            },
                                            {
                                                "source": "192.168.100.10",
                                                "text": "   AT+WMODE: Set/Get the WIFI Operation Mode (AP or STA).",
                                                "hex": "20202041542b574d4f44453a205365742f476574207468652057494649204f7065726174696f6e204d6f646520284150206f7220535441292e0d0a",
                                            },
                                        ],
                                        "text": '   AT+: NoNE command, reply "+ok".\n   AT+WMODE: Set/Get the WIFI Operation Mode (AP or STA).',
                                        "redacted": False,
                                    },
                                },
                                "wskey": {
                                    "summary": "Key is masked by default",
                                    "value": {
                                        "ok": True,
                                        "kit": "downstairs-office",
                                        "host": "192.168.100.10",
                                        "command": "AT+WSKEY",
                                        "wire": "AT+WSKEY\r",
                                        "handshake": ["+ERR=-1"],
                                        "replies": [
                                            {
                                                "source": "192.168.100.10",
                                                "text": "+ok=WPA2PSK,AES,<redacted>",
                                            }
                                        ],
                                        "text": "+ok=WPA2PSK,AES,<redacted>",
                                        "redacted": True,
                                    },
                                },
                            },
                        }
                    },
                },
                "400": ERROR_RESPONSE,
                "404": ERROR_RESPONSE,
                "502": ERROR_RESPONSE,
                "504": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/mode": {
        "post": {
            "summary": "Set mode, fan, flags, and temperature",
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ModeRequest"}
                    }
                },
            },
            "responses": {
                "200": OK_RESPONSE,
                "400": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/temperature": {
        "post": {
            "summary": "Set target temperature",
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "$ref": "#/components/schemas/TemperatureRequest"
                        }
                    }
                },
            },
            "responses": {
                "200": OK_RESPONSE,
                "400": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/fan": {
        "post": {
            "summary": "Set fan speed",
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/FanRequest"}
                    }
                },
            },
            "responses": {
                "200": OK_RESPONSE,
                "400": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/history": {
        "get": {
            "summary": "Recent status history",
            "parameters": [
                NAME_PARAMETER,
                {
                    "name": "limit",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "integer", "minimum": 1, "maximum": 1000},
                },
            ],
            "responses": {
                "200": json_response(
                    {"$ref": "#/components/schemas/HistoryResponse"}
                ),
                "400": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/logs": {
        "get": {
            "summary": "Recent cloud/telemetry logs for one kit",
            "description": (
                "Plaintext UDP 20911 debug/key/time logs. The sender is the "
                "packet header source MAC; the source IP is only a fallback. "
                "Status reports stay in /history; keep-alives are not stored."
            ),
            "parameters": [
                NAME_PARAMETER,
                {
                    "name": "limit",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 1000,
                        "default": 200,
                    },
                },
                {
                    "name": "kind",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "string",
                        "enum": ["debug", "key_request", "time_sync"],
                    },
                },
            ],
            "responses": {
                "200": {
                    "description": "Cloud logs",
                    "content": {
                        "application/json": {
                            "schema": {
                                "$ref": "#/components/schemas/LogsResponse"
                            },
                            "example": {
                                "logs": [
                                    {
                                        "id": 1,
                                        "timestamp": 1797119558.4,
                                        "kit": "downstairs-office",
                                        "source_ip": "192.168.100.10",
                                        "source_mac": "ac:cf:23:00:00:01",
                                        "command": 245,
                                        "subcommand": 66,
                                        "kind": "debug",
                                        "text": "BLE NAK [41]",
                                        "hex": "f50011...",
                                    }
                                ]
                            },
                        }
                    },
                },
                "400": ERROR_RESPONSE,
                "404": ERROR_RESPONSE,
            },
        }
    },
    "/logs": {
        "get": {
            "summary": "Recent cloud/telemetry logs across kits",
            "parameters": [
                {
                    "name": "kit",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string"},
                },
                {
                    "name": "limit",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 1000,
                        "default": 200,
                    },
                },
                {
                    "name": "kind",
                    "in": "query",
                    "required": False,
                    "schema": {
                        "type": "string",
                        "enum": ["debug", "key_request", "time_sync"],
                    },
                },
            ],
            "responses": {
                "200": {
                    "description": "Cloud logs",
                    "content": {
                        "application/json": {
                            "schema": {
                                "$ref": "#/components/schemas/LogsResponse"
                            }
                        }
                    },
                },
                "400": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/report": {
        "get": {
            "summary": "Self-contained HTML history report",
            "parameters": [
                NAME_PARAMETER,
                {
                    "name": "from",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string"},
                    "description": "Unix timestamp or ISO-8601 datetime",
                },
                {
                    "name": "to",
                    "in": "query",
                    "required": False,
                    "schema": {"type": "string"},
                    "description": "Unix timestamp or ISO-8601 datetime",
                },
            ],
            "responses": {
                "200": {
                    "description": "HTML report",
                    "content": {
                        "text/html": {"schema": {"type": "string"}}
                    },
                },
                "400": ERROR_RESPONSE,
                "404": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/ir": {
        "get": {
            "summary": "Last IR-unit status",
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": json_response(
                    {
                        "type": "object",
                        "properties": {
                            "ir": {
                                "nullable": True,
                                "allOf": [
                                    {"$ref": "#/components/schemas/IRStatus"}
                                ],
                            }
                        },
                    }
                ),
                "404": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/ir/query": {
        "post": {
            "summary": "Force an IR-unit status query",
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": OK_RESPONSE,
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/learn": {
        "post": {
            "summary": "Enter or leave IR learning mode",
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/LearnRequest"}
                    }
                },
            },
            "responses": {
                "200": OK_RESPONSE,
                "400": ERROR_RESPONSE,
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/beep": {
        "post": {
            "summary": "Send one learning-mode beep frame",
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": OK_RESPONSE,
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/codec": {
        "post": {
            "summary": "Store an IR codec and sensor mode",
            "parameters": [NAME_PARAMETER],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/CodecRequest"}
                    }
                },
            },
            "responses": {
                "200": OK_RESPONSE,
                "400": ERROR_RESPONSE,
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/kits/{name}/calibrate": {
        "post": {
            "summary": "Calibrate vibration zero and store configuration",
            "parameters": [NAME_PARAMETER],
            "responses": {
                "200": OK_RESPONSE,
                "404": ERROR_RESPONSE,
                "500": ERROR_RESPONSE,
            },
        }
    },
    "/events": {
        "get": {
            "summary": "Server-Sent Events live stream",
            "security": [{"bearerAuth": []}, {"queryToken": []}],
            "responses": {
                "200": {
                    "description": "Event stream",
                    "content": {"text/event-stream": {"schema": {"type": "string"}}},
                },
                "401": ERROR_RESPONSE,
                "503": ERROR_RESPONSE,
            },
        }
    },
}

OPENAPI_SPEC: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {
        "title": "intel_sensor_kit daemon API",
        "version": "0.1.0",
        "description": (
            "Local-first control for BGH Smart Control Kit (HPA-4911) devices. "
            "Use the Authorize button with the API token for protected endpoints. "
            "The query-token scheme exists for browser EventSource/stream access."
        ),
    },
    "servers": [{"url": "/"}],
    "security": [{"bearerAuth": []}, {"queryToken": []}],
    "paths": PATHS,
    "components": {
        "securitySchemes": {
            "bearerAuth": {"type": "http", "scheme": "bearer"},
            "queryToken": {"type": "apiKey", "in": "query", "name": "token"},
        },
        "schemas": SCHEMAS,
    },
}

OPENAPI_JSON = json.dumps(OPENAPI_SPEC, indent=2)

SWAGGER_UI_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>intel_sensor_kit API docs</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.ui = SwaggerUIBundle({
      url: '/openapi.json',
      dom_id: '#swagger-ui',
      deepLinking: true,
      persistAuthorization: true,
      tryItOutEnabled: true
    });
  </script>
</body>
</html>
"""
