"""Unsolicited status replies shared by both ToPrint dialects.

Copyright 2026 Daniel Banecki (TiMini-Print).
Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.

Adapted from TiMini-Print commit ``361af97b7559fd7c8f77323b66ccd6a9388b6b44``.
See NOTICE for attribution.
"""

from __future__ import annotations

from ..status import PrinterStatusCode


def decode_status(status: int) -> tuple[PrinterStatusCode, ...]:
    """Return the blocking conditions of one status byte."""
    reasons = []
    if status & 0x01:
        reasons.append(PrinterStatusCode.PAPER_OUT)
    if status & 0x02:
        reasons.append(PrinterStatusCode.COVER_OPEN)
    # Low battery is a mask of two bits, and bit 2 alone means nothing.
    if status & 0x05 == 0x05:
        reasons.append(PrinterStatusCode.LOW_BATTERY)
    return tuple(reasons)


class ToPrintReplyDecoder:
    """Skip ``AA xx`` mode replies. Every other byte is a status."""

    def __init__(self) -> None:
        self._mode_prefix = False

    def feed(self, payload: bytes) -> bytes:
        statuses = bytearray()
        for value in payload:
            if self._mode_prefix:
                self._mode_prefix = False
            elif value == 0xAA:
                self._mode_prefix = True
            else:
                statuses.append(value)
        return bytes(statuses)
