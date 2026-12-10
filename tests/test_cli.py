"""Unit tests for the CLI entry point."""

from __future__ import annotations

import unittest
from contextlib import redirect_stdout
from io import StringIO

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


if __name__ == "__main__":
    unittest.main()
