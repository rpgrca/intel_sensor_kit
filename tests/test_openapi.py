"""Unit tests for the OpenAPI spec and Swagger UI page."""

from __future__ import annotations

import json
import unittest

from intel_sensor_kit.openapi import OPENAPI_JSON, OPENAPI_SPEC, SWAGGER_UI_HTML


class OpenApiTests(unittest.TestCase):
    def test_spec_is_openapi_3(self) -> None:
        self.assertTrue(OPENAPI_SPEC["openapi"].startswith("3."))
        self.assertEqual(OPENAPI_SPEC["info"]["title"], "intel_sensor_kit daemon API")

    def test_expected_paths_exist(self) -> None:
        paths = OPENAPI_SPEC["paths"]
        for path in (
            "/health",
            "/kits",
            "/kits/{name}",
            "/kits/{name}/on",
            "/kits/{name}/off",
            "/kits/{name}/resync",
            "/kits/{name}/at",
            "/kits/{name}/mode",
            "/kits/{name}/temperature",
            "/kits/{name}/fan",
            "/kits/{name}/history",
            "/kits/{name}/logs",
            "/logs",
            "/kits/{name}/ir",
            "/kits/{name}/ir/query",
            "/kits/{name}/report",
            "/kits/{name}/learn",
            "/kits/{name}/beep",
            "/kits/{name}/codec",
            "/kits/{name}/calibrate",
            "/events",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)

    def test_security_schemes_and_schemas(self) -> None:
        components = OPENAPI_SPEC["components"]
        self.assertIn("bearerAuth", components["securitySchemes"])
        self.assertIn("queryToken", components["securitySchemes"])
        for schema in (
            "Error",
            "AtCommandRequest",
            "AtReply",
            "AtCommandResponse",
            "CloudLog",
            "LogsResponse",
            "Status",
            "IRStatus",
            "KitState",
            "ModeRequest",
            "TemperatureRequest",
            "FanRequest",
            "LearnRequest",
            "CodecRequest",
            "HistoryRecord",
            "HistoryResponse",
        ):
            with self.subTest(schema=schema):
                self.assertIn(schema, components["schemas"])

        ir_properties = components["schemas"]["IRStatus"]["properties"]
        for field in ("present", "low_battery", "age_seconds"):
            with self.subTest(field=field):
                self.assertIn(field, ir_properties)

        kit_properties = components["schemas"]["KitState"]["properties"]
        for field in ("learn_mode", "detected_codec", "configured_codec", "configured_sensor"):
            with self.subTest(field=field):
                self.assertIn(field, kit_properties)

    def test_at_command_examples(self) -> None:
        post = OPENAPI_SPEC["paths"]["/kits/{name}/at"]["post"]
        examples = post["requestBody"]["content"]["application/json"]["examples"]
        for name in ("wmode", "at_h", "scan", "ping", "wskey_redacted"):
            with self.subTest(example=name):
                self.assertIn(name, examples)
        responses = post["responses"]
        for status in ("200", "400", "404", "502", "504"):
            with self.subTest(status=status):
                self.assertIn(status, responses)

    def test_json_is_serializable(self) -> None:
        parsed = json.loads(OPENAPI_JSON)
        self.assertEqual(parsed["openapi"], OPENAPI_SPEC["openapi"])

    def test_swagger_ui_html(self) -> None:
        self.assertIn("SwaggerUIBundle", SWAGGER_UI_HTML)
        self.assertIn("/openapi.json", SWAGGER_UI_HTML)
        self.assertIn("swagger-ui", SWAGGER_UI_HTML)


if __name__ == "__main__":
    unittest.main()
