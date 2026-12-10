"""Unit tests for the real CLI commands."""

from __future__ import annotations

import json
import unittest
from io import StringIO

from intel_sensor_kit import cli, protocol
from intel_sensor_kit.client import Device

HOST = "192.168.1.50"
MAC = "ac:cf:23:77:fb:fe"
MAC_BYTES = bytes.fromhex("accf2377fbfe")
STATUS = protocol.Status(
    mode=protocol.MODE_COOL,
    fan=protocol.FAN_MEDIUM,
    flags=0x00,
    measured_temperature=24.3,
    target_temperature=24.0,
    timer_on_minutes=0,
    timer_off_minutes=0,
)
IR_STATUS = protocol.IRStatus(rssi=71, battery=3723, ir_mac="fe:46:10:3e:8b:aa")
DEVICE = Device(
    host=HOST,
    mac=MAC_BYTES,
    model="HPA-4911",
    firmware="1.0.0.17",
)


class FakeClient:
    def __init__(
        self,
        *,
        status: protocol.Status | None = STATUS,
        ir_status: protocol.IRStatus | None = IR_STATUS,
        result: bool = True,
    ) -> None:
        self.status = status
        self.ir_status_value = ir_status
        self.result = result
        self.calls: list[object] = []
        self.closed = False

    def subscribe(self) -> bool:
        self.calls.append("subscribe")
        return self.result

    def poll(self) -> protocol.Status | None:
        self.calls.append("poll")
        return self.status

    def set_mode(self, mode: int, **kwargs: object) -> bool:
        self.calls.append(("set_mode", mode, kwargs))
        return self.result

    def ir_status(self) -> protocol.IRStatus | None:
        self.calls.append("ir_status")
        return self.ir_status_value

    def set_learn_mode(self, enabled: bool) -> bool:
        self.calls.append(("set_learn_mode", enabled))
        return self.result

    def set_codec(self, codec: int, sensor: int = 0) -> bool:
        self.calls.append(("set_codec", codec, sensor))
        return self.result

    def calibrate_and_store(self) -> bool:
        self.calls.append("calibrate_and_store")
        return self.result

    def beep(self) -> bool:
        self.calls.append("beep")
        return self.result

    def close(self) -> None:
        self.closed = True


class CliCommandTests(unittest.TestCase):
    def run_cli(
        self,
        argv: list[str],
        *,
        client: FakeClient | None = None,
        devices: list[Device] | None = None,
        sleep=None,
    ) -> tuple[int, str, str, list[object]]:
        out = StringIO()
        err = StringIO()
        calls: list[object] = []

        kwargs = {"out": out, "err": err}
        if sleep is not None:
            kwargs["sleep"] = sleep
        if client is not None:

            def factory(host: str, mac: str) -> FakeClient:
                calls.append((host, mac))
                return client

            kwargs["client_factory"] = factory
        if devices is not None:

            def discover_fn(hosts, timeout: float) -> list[Device]:
                calls.append(("discover", list(hosts), timeout))
                return devices

            kwargs["discover_fn"] = discover_fn

        result = cli.main(argv, **kwargs)
        return result, out.getvalue(), err.getvalue(), calls

    def test_discover_table(self) -> None:
        result, out, err, calls = self.run_cli(
            ["discover", "--host", HOST, "--timeout", "0.25"],
            devices=[DEVICE],
        )

        self.assertEqual(result, 0)
        self.assertIn(HOST, out)
        self.assertIn("ac:cf:23:77:fb:fe", out)
        self.assertIn("HPA-4911", out)
        self.assertIn(("discover", [HOST], 0.25), calls)
        self.assertEqual(err, "")

    def test_discover_json(self) -> None:
        result, out, _, _ = self.run_cli(
            ["--json", "discover", "--host", HOST],
            devices=[DEVICE],
        )

        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertEqual(data[0]["host"], HOST)
        self.assertEqual(data[0]["mac"], "ac:cf:23:77:fb:fe")
        self.assertEqual(data[0]["model"], "HPA-4911")
        self.assertEqual(data[0]["firmware"], "1.0.0.17")

    def test_discover_subnet_expands_hosts(self) -> None:
        result, _, _, calls = self.run_cli(
            ["discover", "--subnet", "192.168.1.0/30"],
            devices=[],
        )

        self.assertEqual(result, 1)
        self.assertIn(("discover", ["192.168.1.1", "192.168.1.2"], 1.0), calls)

    def test_discover_without_targets(self) -> None:
        result, _, err, _ = self.run_cli(["discover"], devices=[])

        self.assertEqual(result, 2)
        self.assertIn("--host", err)

    def test_status_human(self) -> None:
        client = FakeClient()
        result, out, err, calls = self.run_cli(
            ["status", "--host", HOST, "--mac", MAC],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertIn("mode: cool", out)
        self.assertIn("fan: medium", out)
        self.assertIn("target: 24.0", out)
        self.assertIn("measured: 24.3", out)
        self.assertEqual(err, "")
        self.assertEqual(calls, [(HOST, MAC)])
        self.assertTrue(client.closed)

    def test_status_subscribes_before_poll(self) -> None:
        client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["status", "--host", HOST, "--mac", MAC],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertEqual(client.calls[:2], ["subscribe", "poll"])

    def test_control_subscribes_before_poll(self) -> None:
        client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC, "--on"],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertEqual(client.calls[:2], ["subscribe", "poll"])

    def test_status_json(self) -> None:
        result, out, _, _ = self.run_cli(
            ["--json", "status", "--host", HOST, "--mac", MAC],
            client=FakeClient(),
        )

        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertEqual(data["mode"], "cool")
        self.assertEqual(data["mode_raw"], protocol.MODE_COOL)
        self.assertEqual(data["fan"], "medium")
        self.assertEqual(data["flags"], 0x00)
        self.assertAlmostEqual(data["measured_temperature"], 24.3)
        self.assertAlmostEqual(data["target_temperature"], 24.0)

    def test_status_no_response(self) -> None:
        client = FakeClient(status=None)
        result, _, err, _ = self.run_cli(
            ["status", "--host", HOST, "--mac", MAC],
            client=client,
        )

        self.assertEqual(result, 1)
        self.assertIn("no status", err)
        self.assertTrue(client.closed)

    def test_control_overrides(self) -> None:
        client = FakeClient()
        result, out, err, _ = self.run_cli(
            [
                "control",
                "--host",
                HOST,
                "--mac",
                MAC,
                "--mode",
                "cool",
                "--temperature",
                "24.5",
                "--fan",
                "high",
                "--swing-horizontal",
                "--turbo",
            ],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertEqual(err, "")
        call = next(call for call in client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(call[1], protocol.MODE_COOL)
        self.assertEqual(
            call[2],
            {"fan": protocol.FAN_HIGH, "flags": 0x18, "temperature": 24.5},
        )
        self.assertIn("command sent", out)

    def test_control_off_and_on(self) -> None:
        off_client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC, "--off"],
            client=off_client,
        )
        self.assertEqual(result, 0)
        off_call = next(call for call in off_client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(off_call[1], protocol.MODE_OFF)

        on_client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC, "--on"],
            client=on_client,
        )
        self.assertEqual(result, 0)
        on_call = next(call for call in on_client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(on_call[1], protocol.MODE_COOL)

    def test_control_without_status_uses_defaults(self) -> None:
        client = FakeClient(status=None)
        result, _, _, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC, "--mode", "cool"],
            client=client,
        )

        self.assertEqual(result, 0)
        call = next(call for call in client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(
            call[2],
            {"fan": protocol.FAN_LOW, "flags": 0, "temperature": 24.0},
        )

    def test_control_send_failure(self) -> None:
        client = FakeClient(result=False)
        result, _, err, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC, "--mode", "cool"],
            client=client,
        )

        self.assertEqual(result, 1)
        self.assertIn("send failed", err)

    def test_ir_human_and_json(self) -> None:
        client = FakeClient()
        result, out, _, _ = self.run_cli(
            ["ir", "--host", HOST, "--mac", MAC],
            client=client,
        )
        self.assertEqual(result, 0)
        self.assertIn("rssi=71", out)
        self.assertIn("battery=3723", out)

        result, out, _, _ = self.run_cli(
            ["--json", "ir", "--host", HOST, "--mac", MAC],
            client=FakeClient(),
        )
        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertEqual(data["rssi"], 71)
        self.assertEqual(data["battery"], 3723)
        self.assertEqual(data["ir_mac"], "fe:46:10:3e:8b:aa")

    def test_ir_no_response(self) -> None:
        result, _, err, _ = self.run_cli(
            ["ir", "--host", HOST, "--mac", MAC],
            client=FakeClient(ir_status=None),
        )

        self.assertEqual(result, 1)
        self.assertIn("no IR status", err)

    def test_beep_count_and_interval(self) -> None:
        client = FakeClient()
        sleeps: list[float] = []
        result, out, _, _ = self.run_cli(
            ["beep", "--host", HOST, "--mac", MAC, "--count", "3", "--interval", "2"],
            client=client,
            sleep=sleeps.append,
        )

        self.assertEqual(result, 0)
        self.assertEqual(client.calls.count("beep"), 3)
        self.assertEqual(sleeps, [2.0, 2.0])
        self.assertIn("3 beep", out)

    def test_beep_single_no_sleep(self) -> None:
        client = FakeClient()
        sleeps: list[float] = []
        result, _, _, _ = self.run_cli(
            ["beep", "--host", HOST, "--mac", MAC],
            client=client,
            sleep=sleeps.append,
        )

        self.assertEqual(result, 0)
        self.assertEqual(client.calls.count("beep"), 1)
        self.assertEqual(sleeps, [])

    def test_learn_on_and_off(self) -> None:
        client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["learn", "--host", HOST, "--mac", MAC, "--on"],
            client=client,
        )
        self.assertEqual(result, 0)
        self.assertIn(("set_learn_mode", True), client.calls)

        result, _, _, _ = self.run_cli(
            ["learn", "--host", HOST, "--mac", MAC, "--off"],
            client=client,
        )
        self.assertEqual(result, 0)
        self.assertIn(("set_learn_mode", False), client.calls)

    def test_learn_codec(self) -> None:
        client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["learn", "--host", HOST, "--mac", MAC, "--codec", "50", "--sensor", "0"],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertIn(("set_codec", 50, 0), client.calls)

    def test_learn_store(self) -> None:
        client = FakeClient()
        result, _, _, _ = self.run_cli(
            ["learn", "--host", HOST, "--mac", MAC, "--store"],
            client=client,
        )

        self.assertEqual(result, 0)
        self.assertIn("calibrate_and_store", client.calls)

    def test_invalid_mode_is_rejected(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            cli.main(
                ["control", "--host", HOST, "--mac", MAC, "--mode", "invalid"],
                out=StringIO(),
                err=StringIO(),
            )

        self.assertEqual(raised.exception.code, 2)

    def test_missing_mac_is_rejected(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            cli.main(
                ["status", "--host", HOST],
                out=StringIO(),
                err=StringIO(),
            )

        self.assertEqual(raised.exception.code, 2)

    def test_discover_invalid_subnet(self) -> None:
        result, _, err, _ = self.run_cli(
            ["discover", "--subnet", "not-a-subnet"],
            devices=[],
        )

        self.assertEqual(result, 2)
        self.assertIn("invalid subnet", err)

    def test_discover_subnet_too_large(self) -> None:
        result, _, err, _ = self.run_cli(
            ["discover", "--subnet", "10.0.0.0/8"],
            devices=[],
        )

        self.assertEqual(result, 2)
        self.assertIn("too large", err)

    def test_control_vertical_swing_and_json(self) -> None:
        client = FakeClient()
        result, out, _, _ = self.run_cli(
            [
                "--json",
                "control",
                "--host",
                HOST,
                "--mac",
                MAC,
                "--swing-vertical",
                "--no-turbo",
            ],
            client=client,
        )

        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertEqual(data["flags"], 0x20)
        self.assertEqual(data["mode_raw"], protocol.MODE_COOL)
        call = next(call for call in client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(call[2]["flags"], 0x20)

    def test_control_default_mode_without_status(self) -> None:
        client = FakeClient(status=None)
        result, _, _, _ = self.run_cli(
            ["control", "--host", HOST, "--mac", MAC],
            client=client,
        )

        self.assertEqual(result, 0)
        call = next(call for call in client.calls if isinstance(call, tuple) and call[0] == "set_mode")
        self.assertEqual(call[1], protocol.MODE_OFF)

    def test_learn_failure(self) -> None:
        result, _, err, _ = self.run_cli(
            ["learn", "--host", HOST, "--mac", MAC, "--on"],
            client=FakeClient(result=False),
        )

        self.assertEqual(result, 1)
        self.assertIn("failed", err)

    def test_learn_json(self) -> None:
        result, out, _, _ = self.run_cli(
            ["--json", "learn", "--host", HOST, "--mac", MAC, "--store"],
            client=FakeClient(),
        )

        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "configuration stored")

    def test_beep_invalid_count(self) -> None:
        result, _, err, _ = self.run_cli(
            ["beep", "--host", HOST, "--mac", MAC, "--count", "0"],
            client=FakeClient(),
        )

        self.assertEqual(result, 2)
        self.assertIn("--count", err)

    def test_beep_failure(self) -> None:
        result, _, err, _ = self.run_cli(
            ["beep", "--host", HOST, "--mac", MAC],
            client=FakeClient(result=False),
        )

        self.assertEqual(result, 1)
        self.assertIn("beep failed", err)

    def test_beep_json(self) -> None:
        result, out, _, _ = self.run_cli(
            ["--json", "beep", "--host", HOST, "--mac", MAC, "--count", "2", "--interval", "1"],
            client=FakeClient(),
            sleep=lambda _: None,
        )

        self.assertEqual(result, 0)
        data = json.loads(out)
        self.assertEqual(data["beeps"], 2)
        self.assertEqual(data["interval"], 1.0)


if __name__ == "__main__":
    unittest.main()
