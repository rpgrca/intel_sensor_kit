"""Command-line interface for intel_sensor_kit."""

from __future__ import annotations

import argparse
import ipaddress
import json
import sys
import time
from collections.abc import Callable
from typing import TextIO

from . import __version__, protocol
from .client import BGHClient, Device, discover

MODE_NAMES: dict[str, int] = {
    "off": protocol.MODE_OFF,
    "cool": protocol.MODE_COOL,
    "heat": protocol.MODE_HEAT,
    "dry": protocol.MODE_DRY,
    "fan": protocol.MODE_FAN,
    "auto": protocol.MODE_AUTO,
}

FAN_NAMES: dict[str, int] = {
    "low": protocol.FAN_LOW,
    "medium": protocol.FAN_MEDIUM,
    "high": protocol.FAN_HIGH,
    "auto": protocol.FAN_AUTO,
}

MODE_LABELS = {value: name for name, value in MODE_NAMES.items()}
FAN_LABELS = {value: name for name, value in FAN_NAMES.items()}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="intel-sensor-kit",
        description="Local-first control for BGH Smart Control Kit (HPA-4911) devices.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable JSON",
    )

    subparsers = parser.add_subparsers(dest="command")

    discover_parser = subparsers.add_parser(
        "discover",
        help="discover kits by unicast enumeration",
    )
    discover_parser.add_argument(
        "--host",
        action="append",
        default=[],
        help="candidate kit IP (repeatable)",
    )
    discover_parser.add_argument(
        "--subnet",
        help="CIDR subnet to scan, e.g. 192.168.1.0/24",
    )
    discover_parser.add_argument(
        "--timeout",
        type=float,
        default=1.0,
        help="discovery timeout in seconds",
    )

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--host", required=True, help="kit IP address")
    common.add_argument("--mac", required=True, help="kit MAC address")

    subparsers.add_parser(
        "status",
        parents=[common],
        help="query and print the current status",
    )

    control_parser = subparsers.add_parser(
        "control",
        parents=[common],
        help="send a control command",
    )
    mode_group = control_parser.add_mutually_exclusive_group()
    mode_group.add_argument("--mode", choices=sorted(MODE_NAMES))
    mode_group.add_argument("--on", action="store_true", help="turn on in cool mode")
    mode_group.add_argument("--off", action="store_true", help="turn off")
    control_parser.add_argument("--temperature", type=float, help="target temperature in Celsius")
    control_parser.add_argument("--fan", choices=sorted(FAN_NAMES))
    horizontal = control_parser.add_mutually_exclusive_group()
    horizontal.add_argument(
        "--swing-horizontal",
        dest="swing_horizontal",
        action="store_true",
        default=None,
    )
    horizontal.add_argument(
        "--no-swing-horizontal",
        dest="swing_horizontal",
        action="store_false",
    )
    vertical = control_parser.add_mutually_exclusive_group()
    vertical.add_argument(
        "--swing-vertical",
        dest="swing_vertical",
        action="store_true",
        default=None,
    )
    vertical.add_argument(
        "--no-swing-vertical",
        dest="swing_vertical",
        action="store_false",
    )
    turbo = control_parser.add_mutually_exclusive_group()
    turbo.add_argument("--turbo", dest="turbo", action="store_true", default=None)
    turbo.add_argument("--no-turbo", dest="turbo", action="store_false")
    control_parser.set_defaults(
        swing_horizontal=None,
        swing_vertical=None,
        turbo=None,
    )

    subparsers.add_parser(
        "ir",
        parents=[common],
        help="query the IR unit status",
    )

    learn_parser = subparsers.add_parser(
        "learn",
        parents=[common],
        help="enter/leave learning mode, set codec, or store configuration",
    )
    learn_group = learn_parser.add_mutually_exclusive_group(required=True)
    learn_group.add_argument("--on", action="store_true", help="enter learning mode")
    learn_group.add_argument("--off", action="store_true", help="leave learning mode")
    learn_group.add_argument("--codec", type=int, help="store an IR codec")
    learn_group.add_argument(
        "--store",
        action="store_true",
        help="calibrate/store the current configuration",
    )
    learn_parser.add_argument("--sensor", type=int, default=0, help="sensor type for --codec")

    beep_parser = subparsers.add_parser(
        "beep",
        parents=[common],
        help="send the learning-mode beep frame",
    )
    beep_parser.add_argument("--count", type=int, default=1, help="number of beeps")
    beep_parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="seconds between beeps",
    )

    return parser


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[str, str], BGHClient] = BGHClient,
    discover_fn: Callable[..., list[Device]] = discover,
    out: TextIO | None = None,
    err: TextIO | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    """Run the CLI and return an exit code."""
    stdout = sys.stdout if out is None else out
    stderr = sys.stderr if err is None else err
    sleeper = time.sleep if sleep is None else sleep

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help(file=stdout)
        return 0

    if args.command == "discover":
        return _cmd_discover(args, discover_fn, stdout, stderr)
    if args.command == "status":
        return _cmd_status(args, client_factory, stdout, stderr)
    if args.command == "control":
        return _cmd_control(args, client_factory, stdout, stderr)
    if args.command == "ir":
        return _cmd_ir(args, client_factory, stdout, stderr)
    if args.command == "learn":
        return _cmd_learn(args, client_factory, stdout, stderr)
    if args.command == "beep":
        return _cmd_beep(args, client_factory, stdout, stderr, sleeper)

    parser.error(f"unknown command: {args.command}")
    return 2


def _cmd_discover(
    args: argparse.Namespace,
    discover_fn: Callable[..., list[Device]],
    out: TextIO,
    err: TextIO,
) -> int:
    hosts = list(dict.fromkeys(args.host))

    if args.subnet:
        try:
            network = ipaddress.ip_network(args.subnet, strict=False)
        except ValueError:
            print(f"invalid subnet: {args.subnet}", file=err)
            return 2
        if network.num_addresses > 4096:
            print("subnet too large; use /20 or smaller", file=err)
            return 2
        hosts.extend(str(host) for host in network.hosts())
        hosts = list(dict.fromkeys(hosts))

    if not hosts:
        print("provide at least one --host or --subnet", file=err)
        return 2

    devices = discover_fn(hosts, timeout=args.timeout)

    if args.json:
        _emit_json([_device_dict(device) for device in devices], out)
    elif not devices:
        print("no kits found", file=err)
    else:
        for device in devices:
            print(
                f"{device.host}\t{protocol.format_mac(device.mac)}"
                f"\t{device.model}\t{device.firmware}",
                file=out,
            )

    return 0 if devices else 1


def _cmd_status(
    args: argparse.Namespace,
    client_factory: Callable[[str, str], BGHClient],
    out: TextIO,
    err: TextIO,
) -> int:
    client = client_factory(args.host, args.mac)
    try:
        client.subscribe()
        status = client.poll()
    finally:
        client.close()

    if status is None:
        print(f"no status response from {args.host}", file=err)
        return 1

    if args.json:
        _emit_json(_status_dict(status), out)
    else:
        _print_status(status, out)
    return 0


def _cmd_control(
    args: argparse.Namespace,
    client_factory: Callable[[str, str], BGHClient],
    out: TextIO,
    err: TextIO,
) -> int:
    client = client_factory(args.host, args.mac)
    try:
        client.subscribe()
        status = client.poll()
        mode = _resolve_mode(args, status)
        fan = FAN_NAMES[args.fan] if args.fan else (
            status.fan if status is not None else protocol.FAN_LOW
        )
        flags = status.flags if status is not None else 0
        if args.swing_horizontal is not None:
            flags = flags | 0x10 if args.swing_horizontal else flags & ~0x10
        if args.swing_vertical is not None:
            flags = flags | 0x20 if args.swing_vertical else flags & ~0x20
        if args.turbo is not None:
            flags = flags | 0x08 if args.turbo else flags & ~0x08
        temperature = args.temperature if args.temperature is not None else (
            status.target_temperature if status is not None else 24.0
        )
        sent = client.set_mode(
            mode,
            fan=fan,
            flags=flags,
            temperature=temperature,
        )
    finally:
        client.close()

    if not sent:
        print("send failed", file=err)
        return 1

    data = {
        "sent": True,
        "mode": MODE_LABELS.get(mode, f"unknown({mode})"),
        "mode_raw": mode,
        "fan": FAN_LABELS.get(fan, f"unknown({fan})"),
        "fan_raw": fan,
        "flags": flags,
        "temperature": temperature,
    }
    if args.json:
        _emit_json(data, out)
    else:
        print(
            f"command sent: mode={data['mode']} fan={data['fan']} "
            f"temperature={temperature:.1f} flags=0x{flags:02x}",
            file=out,
        )
    return 0


def _cmd_ir(
    args: argparse.Namespace,
    client_factory: Callable[[str, str], BGHClient],
    out: TextIO,
    err: TextIO,
) -> int:
    client = client_factory(args.host, args.mac)
    try:
        status = client.ir_status()
    finally:
        client.close()

    if status is None:
        print(f"no IR status response from {args.host}", file=err)
        return 1

    if args.json:
        _emit_json(
            {
                "rssi": status.rssi,
                "battery": status.battery,
                "ir_mac": status.ir_mac,
            },
            out,
        )
    else:
        print(
            f"IR: rssi={status.rssi} battery={status.battery} mac={status.ir_mac}",
            file=out,
        )
    return 0


def _cmd_learn(
    args: argparse.Namespace,
    client_factory: Callable[[str, str], BGHClient],
    out: TextIO,
    err: TextIO,
) -> int:
    client = client_factory(args.host, args.mac)
    try:
        if args.on:
            result = client.set_learn_mode(True)
            action = "learning mode on"
        elif args.off:
            result = client.set_learn_mode(False)
            action = "learning mode off"
        elif args.codec is not None:
            result = client.set_codec(args.codec, args.sensor)
            action = f"codec {args.codec} sensor {args.sensor}"
        else:
            result = client.calibrate_and_store()
            action = "configuration stored"
    finally:
        client.close()

    if not result:
        print(f"{action} failed", file=err)
        return 1

    if args.json:
        _emit_json({"ok": True, "action": action}, out)
    else:
        print(action, file=out)
    return 0


def _cmd_beep(
    args: argparse.Namespace,
    client_factory: Callable[[str, str], BGHClient],
    out: TextIO,
    err: TextIO,
    sleep: Callable[[float], None],
) -> int:
    if args.count < 1:
        print("--count must be at least 1", file=err)
        return 2

    client = client_factory(args.host, args.mac)
    try:
        for index in range(args.count):
            if not client.beep():
                print("beep failed", file=err)
                return 1
            if index + 1 < args.count:
                sleep(args.interval)
    finally:
        client.close()

    if args.json:
        _emit_json({"beeps": args.count, "interval": args.interval}, out)
    else:
        print(f"sent {args.count} beep(s) every {args.interval:.1f}s", file=out)
    return 0


def _resolve_mode(args: argparse.Namespace, status: protocol.Status | None) -> int:
    if args.off:
        return protocol.MODE_OFF
    if args.on:
        return protocol.MODE_COOL
    if args.mode:
        return MODE_NAMES[args.mode]
    return status.mode if status is not None else protocol.MODE_OFF


def _status_dict(status: protocol.Status) -> dict[str, object]:
    return {
        "mode": MODE_LABELS.get(status.mode, f"unknown({status.mode})"),
        "mode_raw": status.mode,
        "fan": FAN_LABELS.get(status.fan, f"unknown({status.fan})"),
        "fan_raw": status.fan,
        "flags": status.flags,
        "is_on": status.is_on,
        "measured_temperature": status.measured_temperature,
        "target_temperature": status.target_temperature,
        "timer_on_minutes": status.timer_on_minutes,
        "timer_off_minutes": status.timer_off_minutes,
    }


def _device_dict(device: Device) -> dict[str, object]:
    return {
        "host": device.host,
        "mac": protocol.format_mac(device.mac),
        "model": device.model,
        "firmware": device.firmware,
    }


def _print_status(status: protocol.Status, out: TextIO) -> None:
    mode = MODE_LABELS.get(status.mode, f"unknown({status.mode})")
    fan = FAN_LABELS.get(status.fan, f"unknown({status.fan})")
    print(f"mode: {mode} ({status.mode})  fan: {fan} ({status.fan})", file=out)
    print(
        f"measured: {status.measured_temperature:.1f}  "
        f"target: {status.target_temperature:.1f}",
        file=out,
    )
    print(f"flags: 0x{status.flags:02x}  on: {status.is_on}", file=out)
    print(
        f"timers: on={status.timer_on_minutes}m off={status.timer_off_minutes}m",
        file=out,
    )


def _emit_json(data: object, out: TextIO) -> None:
    json.dump(data, out, indent=2)
    out.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
