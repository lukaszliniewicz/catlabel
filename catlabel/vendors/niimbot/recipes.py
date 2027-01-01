"""How each Niimbot model starts, sizes and finishes a label.

Every label is a print of its own. The sequences follow the print tasks of
niimbluelib (MIT, https://github.com/MultiMote/niimbluelib, 4334e54), and those of
D11 and D110 also TiMini-Print v0.8.1.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import Enum, auto


class Finish(Enum):
    """How a printer says that the label is done."""

    PAGE_EVENT = auto()  # It sends the page number by itself.
    STATUS = auto()  # It gives the page number when asked.
    END_PRINT = auto()  # It answers "still printing" to the last command.


@dataclass(frozen=True)
class PrintRecipe:
    start: bytes
    page_size_length: int
    finish: Finish
    clears_page: bool = False
    starts_page: bool = True
    sets_quantity: bool = False
    counts_whole_rows: bool = False

    def page_size(self, rows: int, columns: int) -> bytes:
        """Rows, columns, copies and unused cutter settings, as far as they are known."""
        fields = struct.pack(">HHH", rows, columns, 1) + bytes(7)
        return fields[: self.page_size_length]


RECIPES = {
    "d11_v1": PrintRecipe(
        start=b"\x01",
        page_size_length=2,
        finish=Finish.PAGE_EVENT,
        clears_page=True,
        sets_quantity=True,
    ),
    "d110": PrintRecipe(
        start=b"\x01",
        page_size_length=4,
        finish=Finish.STATUS,
        clears_page=True,
        sets_quantity=True,
    ),
    "b21_v1": PrintRecipe(
        start=b"\x01",
        page_size_length=4,
        finish=Finish.END_PRINT,
        counts_whole_rows=True,
    ),
    # From here on, the start names one page in one colour.
    "b1": PrintRecipe(
        start=bytes.fromhex("00 01 00 00 00 00 00"),
        page_size_length=6,
        finish=Finish.STATUS,
    ),
    "d110m_v4": PrintRecipe(
        start=bytes.fromhex("00 01 00 00 00 00 00 01 00"),
        page_size_length=13,
        finish=Finish.STATUS,
        starts_page=False,
    ),
}

# These models changed their protocol and kept their name.
_BY_PROTOCOL_VERSION = {
    "d11_auto": ({1: "d110", 2: "d110"}, "d11_v1"),
    "d110m_auto": ({4: "d110m_v4"}, "b1"),
}

VARIANTS = frozenset(RECIPES) | frozenset(_BY_PROTOCOL_VERSION)


# The Bluetooth names of each model, and the print recipe that belongs to them. A D11
# or D110_M settles its recipe with the printer, because both changed their protocol.
MODEL_NAMES = {
    "D110": {"D110": "d110", "D11": "d11_auto"},
    # Only to be chosen by hand, for a D11 that does not say which protocol it has.
    "D11_V1": {"D11_V1": "d11_v1"},
    "D11S": {"D11S": "d11_v1"},
    "D110_M": {"D110_M": "d110m_auto"},
    "D11_H": {"D11_H": "d110m_v4", "D11_PRO": "d110m_v4"},
    "D101": {"D101": "b1"},
    "N1": {"N1": "b1"},
    "B18": {"B18": "b21_v1", "B18S": "b21_v1"},
    "B1": {"B1": "b1"},
    "B21": {"B21": "b21_v1", "B21S": "d110", "B21S_C2B": "d110", "B21_C2B": "b1"},
    "B1_PRO": {"B1_PRO": "d110m_v4", "B21_PRO": "d110m_v4"},
    "B3S": {"B3S": "b21_v1", "B24": "b21_v1"},
    "M2_H": {"M2_H": "b1"},
}


@dataclass(frozen=True)
class KnownModel:
    name: str
    dpi: int
    variant: str


# What the printer itself says it is, which a Bluetooth name does not always show.
KNOWN_MODELS = {
    512: KnownModel("D11", 203, "d11_auto"),
    514: KnownModel("D11S", 203, "d11_v1"),
    528: KnownModel("D11_H", 300, "d110m_v4"),
    531: KnownModel("D11 Pro", 300, "d110m_v4"),
    768: KnownModel("B21", 203, "b21_v1"),
    771: KnownModel("B21 C2B", 203, "b1"),
    775: KnownModel("B21 C2B", 203, "b1"),
    776: KnownModel("B21S C2B", 203, "d110"),
    777: KnownModel("B21S", 203, "d110"),
    785: KnownModel("B21 Pro", 300, "d110m_v4"),
    2304: KnownModel("D110", 203, "d110"),
    2305: KnownModel("D110", 203, "d110"),
    2320: KnownModel("D110_M", 203, "d110m_auto"),
    2560: KnownModel("D101", 203, "b1"),
    3586: KnownModel("N1", 203, "b1"),
    4096: KnownModel("B1", 203, "b1"),
    4097: KnownModel("B1 Pro", 300, "d110m_v4"),
    4608: KnownModel("M2_H", 300, "b1"),
}


def recipe_name(variant: str, protocol_version: int | None) -> str:
    """Settle a variant that depends on the protocol version the printer reports."""
    if variant not in _BY_PROTOCOL_VERSION:
        return variant
    versions, otherwise = _BY_PROTOCOL_VERSION[variant]
    return versions.get(protocol_version or 0, otherwise)
