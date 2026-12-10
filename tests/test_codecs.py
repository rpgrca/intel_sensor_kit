"""Unit tests for the IR codec table."""

from __future__ import annotations

import unittest

from ddt import data, ddt, unpack

from intel_sensor_kit import codecs


@ddt
class CodecTests(unittest.TestCase):
    @data(
        (1, "Midea", True),
        (10, "Samsung short", True),
        (12, "Samsung mid", True),
        (13, "Samsung long", True),
        (20, "Gree", True),
        (30, "DeLonghi", True),
        (40, "White-Westinghouse", False),
        (50, "TCL1", True),
        (51, "TCL2", True),
        (60, "LG", False),
        (70, "Hisense", False),
        (71, "Hisense old", True),
        (80, "AUX1", True),
        (81, "AUX2", False),
        (90, "Chigo", True),
        (100, "Goodman", True),
        (110, "Toshiba", False),
        (111, "Carrier", True),
        (120, "RC5", False),
        (130, "York", True),
        (140, "Haier", True),
        (150, "MKTECH", True),
    )
    @unpack
    def test_codec_metadata(self, codec: int, name: str, non_toggle: bool) -> None:
        self.assertEqual(codecs.name(codec), name)
        self.assertEqual(codecs.is_non_toggle(codec), non_toggle)

    def test_unknown_codec(self) -> None:
        self.assertEqual(codecs.name(999), "unknown")
        self.assertFalse(codecs.is_non_toggle(999))

    def test_non_toggle_set_matches_app(self) -> None:
        self.assertEqual(
            codecs.NON_TOGGLE_CODECS,
            frozenset({1, 10, 12, 13, 20, 30, 50, 51, 71, 80, 90, 100, 111, 130, 140, 150}),
        )


if __name__ == "__main__":
    unittest.main()
