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
