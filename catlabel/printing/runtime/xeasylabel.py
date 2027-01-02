"""Number the frames of an HP6-C job, and stop it when the printer reports a fault.

Copyright 2026 Daniel Banecki (TiMini-Print).
Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.

Adapted from TiMini-Print commit ``361af97b7559fd7c8f77323b66ccd6a9388b6b44``:
timiniprint/printing/runtime/xeasylabel.py. See NOTICE for attribution.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ...protocol.families.yk_astra_session import AstraP1Status
from ...protocol.families.yk_common import resequence_yk_frame
from ...protocol.job import ProtocolJob
from ...protocol.status import PrinterStatusCode
from ...protocol.steps import ProtocolStep
from ..errors import PrinterNotReadyError, naming_faults
from .base import RuntimeSessionApi
from .yk_astra_p1 import AstraP1RuntimeController


class XEasyLabelRuntimeController(AstraP1RuntimeController):
    def __init__(self) -> None:
        super().__init__()
        self._astra_state.next_sequence = 1
        self._job_active = False
        self._fault: PrinterNotReadyError | None = None

    @asynccontextmanager
    async def job_scope(
        self, session: RuntimeSessionApi, job: ProtocolJob, *, timeout: float
    ) -> AsyncIterator[None]:
        _ = session, job, timeout
        self._fault = _fault(self._astra_state.last_status)
        self._raise_fault()
        self._reset_completion_tracking()
        self._job_active = True
        try:
            with naming_faults(self._raise_fault):
                yield
        finally:
            self._job_active = False

    async def before_write(
        self, session: RuntimeSessionApi, *, size: int, timeout: float
    ) -> None:
        _ = session, size, timeout
        if self._job_active:
            self._raise_fault()

    async def send_protocol_steps(
        self,
        session: RuntimeSessionApi,
        steps: tuple[ProtocolStep, ...],
        *,
        timeout: float,
    ) -> bool:
        """Go on counting from the questions and jobs that were sent before."""
        _ = timeout
        for step in steps:
            frame = resequence_yk_frame(step.data, sequence=self._take_sequence())
            await session.send_standard_payload(frame)
        return True

    def on_standard_send_started(self, session: RuntimeSessionApi) -> None:
        """Keep what was heard so far, because every frame is a send of its own."""

    def _consume_status(
        self, session: RuntimeSessionApi, status: AstraP1Status
    ) -> None:
        super()._consume_status(session, status)
        if status.is_printing:
            self._astra_state.finished = False
        elif self._job_active and status.command == 0x81:
            # The printer may finish a short label before it says that it has begun.
            self._astra_state.finished = True
        # Keep the first fault of a job, even if the printer recovers.
        if self._job_active and self._fault is None:
            self._fault = _fault(status)

    def _completion_reply(self, data: bytes) -> bool:
        return self._fault is not None or super()._completion_reply(data)

    def _consume_completed_job(self) -> bool:
        self._raise_fault()
        return super()._consume_completed_job()

    def _raise_fault(self) -> None:
        if self._fault is not None:
            raise self._fault


def _fault(status: AstraP1Status | None) -> PrinterNotReadyError | None:
    if status is None:
        return None
    conditions = {
        PrinterStatusCode.PAPER_OUT: status.paper_out,
        PrinterStatusCode.COVER_OPEN: status.cover_open,
        PrinterStatusCode.OVERHEATED: status.overheating,
        PrinterStatusCode.LOW_BATTERY: status.low_battery,
        PrinterStatusCode.CUTTER: not status.cutter_ready,
    }
    reasons = [code for code, applies in conditions.items() if applies]
    if not reasons:
        return None
    return PrinterNotReadyError(f"HP6-C status 0x{status.status_bits:04x}", *reasons)


__all__ = ["XEasyLabelRuntimeController"]
