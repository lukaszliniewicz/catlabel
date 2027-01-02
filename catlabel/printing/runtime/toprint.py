"""Stop a ToPrint job when the printer says it cannot print.

Copyright 2026 Daniel Banecki (TiMini-Print).
Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.

Adapted from TiMini-Print commit ``361af97b7559fd7c8f77323b66ccd6a9388b6b44``.
See NOTICE for attribution. The printer sends its status unasked; it neither
answers a status query nor confirms that a label is finished.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ...protocol.families.toprint_replies import ToPrintReplyDecoder, decode_status
from ...protocol.job import ProtocolJob
from ..errors import PrinterNotReadyError, naming_faults
from .base import RuntimeController, RuntimeSessionApi


class ToPrintRuntimeController(RuntimeController):
    def __init__(self) -> None:
        self._decoder = ToPrintReplyDecoder()
        self._status = 0
        self._job_fault: int | None = None
        self._active = False

    @asynccontextmanager
    async def job_scope(
        self, session: RuntimeSessionApi, job: ProtocolJob, *, timeout: float
    ) -> AsyncIterator[None]:
        _ = session, job, timeout
        self._job_fault = self._status if decode_status(self._status) else None
        self._raise_fault()
        self._active = True
        try:
            with naming_faults(self._raise_fault):
                yield
        finally:
            self._active = False

    async def before_write(
        self, session: RuntimeSessionApi, *, size: int, timeout: float
    ) -> None:
        _ = session, size, timeout
        if self._active:
            self._raise_fault()

    def _raise_fault(self) -> None:
        if self._job_fault is not None:
            raise PrinterNotReadyError(
                f"ToPrint status 0x{self._job_fault:02x}",
                *decode_status(self._job_fault),
            )

    def handle_notification(self, session: RuntimeSessionApi, payload: bytes) -> None:
        for status in self._decoder.feed(payload):
            if status != self._status:
                session.report_debug(f"ToPrint status 0x{status:02x}")
            self._status = status
            # Keep the first fault of a job, even if the printer recovers.
            if self._active and self._job_fault is None and decode_status(status):
                self._job_fault = status
