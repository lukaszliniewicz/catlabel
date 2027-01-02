"""Conditions a printer can report, whichever protocol it speaks."""

from __future__ import annotations

from enum import StrEnum


class PrinterStatusCode(StrEnum):
    """Each protocol family decodes its own replies into these codes.

    ``NOT_READY`` and ``PRINTER_ERROR`` keep a refusal or fault whose physical
    cause is unknown. A missing reply or a timeout is not a printer condition.
    """

    PAPER_OUT = "paper_out"
    COVER_OPEN = "cover_open"
    OVERHEATED = "overheated"
    LOW_BATTERY = "low_battery"
    RIBBON = "ribbon"
    CUTTER = "cutter"
    BUSY = "busy"
    NOT_READY = "not_ready"
    PRINTER_ERROR = "printer_error"
