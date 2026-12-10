"""Unit tests for the CLI entry point."""

from __future__ import annotations

import runpy
import sys
import unittest
import warnings
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from intel_sensor_kit import cli


class CliTests(unittest.TestCase):
    def test_version_exits_zero(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            cli.main(["--version"])
        self.assertEqual(raised.exception.code, 0)

    def test_no_args_prints_help(self) -> None:
        output = StringIO()
        with redirect_stdout(output):
            result = cli.main([])
        self.assertEqual(result, 0)
        self.assertIn("usage:", output.getvalue())

    def test_module_entry_point(self) -> None:
        with (
            patch.object(sys, "argv", ["intel-sensor-kit"]),
            redirect_stdout(StringIO()),
            warnings.catch_warnings(),
            self.assertRaises(SystemExit) as raised,
        ):
            warnings.simplefilter("ignore", RuntimeWarning)
            runpy.run_module("intel_sensor_kit.cli", run_name="__main__")
        self.assertEqual(raised.exception.code, 0)

    def test_package_module_entry_point(self) -> None:
        with (
            patch.object(sys, "argv", ["intel-sensor-kit"]),
            redirect_stdout(StringIO()),
            warnings.catch_warnings(),
            self.assertRaises(SystemExit) as raised,
        ):
            warnings.simplefilter("ignore", RuntimeWarning)
            runpy.run_module("intel_sensor_kit", run_name="__main__")
        self.assertEqual(raised.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
