"""Printer conditions that stop a job, adapted from TiMini-Print.

Source: 361af97b7559fd7c8f77323b66ccd6a9388b6b44. See NOTICE for attribution.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, cast

from ..protocol.status import PrinterStatusCode

_MESSAGES = {
    PrinterStatusCode.PAPER_OUT: ("The printer is out of paper.", "Load paper."),
    PrinterStatusCode.COVER_OPEN: ("The printer's cover is open.", "Close the cover."),
    PrinterStatusCode.OVERHEATED: (
        "The print head is too hot.",
        "Let the printer cool down.",
    ),
    PrinterStatusCode.LOW_BATTERY: (
        "The printer's battery is too low.",
        "Charge the printer.",
    ),
    PrinterStatusCode.RIBBON: (
        "The printer's ribbon is missing, used up or of the wrong type.",
        "Fit a suitable ribbon.",
    ),
    PrinterStatusCode.CUTTER: (
        "The printer's cutter is not in its place.",
        "Push the cutter back.",
    ),
    PrinterStatusCode.BUSY: (
        "The printer is still busy.",
        "Wait until it has finished.",
    ),
    PrinterStatusCode.NOT_READY: (
        "The printer is not ready.",
        "Check the paper and the cover.",
    ),
    PrinterStatusCode.PRINTER_ERROR: (
        "The printer reported a fault.",
        "Check the paper, the cover and the battery.",
    ),
}


def mark_delivery(error: Exception, *, uncertain: bool) -> None:
    """Note on an error whether any label may have been printed before it."""
    cast(Any, error).delivery_uncertain = uncertain


@contextmanager
def before_printing() -> Iterator[None]:
    """Mark every error in this block as one that came before any label data."""
    try:
        yield
    except Exception as error:
        mark_delivery(error, uncertain=False)
        raise


@contextmanager
def naming_faults(raise_fault: Callable[[], None]) -> Iterator[None]:
    """Report a fault the printer named instead of the failure that followed it.

    A printer that stops often falls silent or drops the connection.
    """
    try:
        yield
    except Exception as error:
        if PrinterNotReadyError.behind(error) is None:
            raise_fault()
        raise
    raise_fault()


class PrinterNotReadyError(RuntimeError):
    """The printer reported a condition that stopped the job.

    The text of the error keeps the protocol's own detail for diagnosis.
    Never retry the job automatically, because labels may already be printed.
    """

    status_code = 503

    def __init__(
        self,
        detail: str,
        reason: PrinterStatusCode,
        *other_reasons: PrinterStatusCode,
    ) -> None:
        super().__init__(detail)
        self.reasons = tuple(dict.fromkeys((reason, *other_reasons)))
        self.delivery_uncertain = True

    @property
    def message(self) -> str:
        """Say what is wrong, in words for the person at the printer."""
        return " ".join(_MESSAGES[reason][0] for reason in self.reasons)

    @property
    def remedy(self) -> str:
        return " ".join(_MESSAGES[reason][1] for reason in self.reasons)

    @classmethod
    def behind(cls, error: BaseException) -> PrinterNotReadyError | None:
        """Find the printer's own reason behind a transport's "write failed"."""
        seen: set[int] = set()
        cause: BaseException | None = error
        while cause is not None and id(cause) not in seen:
            if isinstance(cause, cls):
                return cause
            seen.add(id(cause))
            cause = cause.__cause__
        return None
