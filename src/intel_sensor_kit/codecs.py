"""IR codec metadata for the HPA-4911 family.

The numbers come from the official app's protocol table. They identify IR
protocol families, not necessarily the air-conditioner brand.
"""

from __future__ import annotations

CODEC_NAMES: dict[int, str] = {
    1: "Midea",
    10: "Samsung short",
    12: "Samsung mid",
    13: "Samsung long",
    20: "Gree",
    30: "DeLonghi",
    40: "White-Westinghouse",
    50: "TCL1",
    51: "TCL2",
    60: "LG",
    70: "Hisense",
    71: "Hisense old",
    80: "AUX1",
    81: "AUX2",
    90: "Chigo",
    100: "Goodman",
    110: "Toshiba",
    111: "Carrier",
    120: "RC5",
    130: "York",
    140: "Haier",
    150: "MKTECH",
}

# Codecs that send discrete on/off commands rather than a single power toggle.
NON_TOGGLE_CODECS: frozenset[int] = frozenset(
    {1, 10, 12, 13, 20, 30, 50, 51, 71, 80, 90, 100, 111, 130, 140, 150}
)


def name(codec: int) -> str:
    """Return a human-readable name for a codec number."""
    return CODEC_NAMES.get(codec, "unknown")


def is_non_toggle(codec: int) -> bool:
    """Return True when the codec uses discrete on/off commands."""
    return codec in NON_TOGGLE_CODECS
