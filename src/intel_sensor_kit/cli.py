"""Command-line entry point.

This is a placeholder until the protocol library is implemented.
"""

from __future__ import annotations

import argparse

from . import __version__


def main(argv: list[str] | None = None) -> int:
    """Run the placeholder CLI."""
    parser = argparse.ArgumentParser(
        prog="intel-sensor-kit",
        description="Local-first control for BGH Smart Control Kit (HPA-4911) devices.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
