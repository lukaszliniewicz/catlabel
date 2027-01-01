"""Keep the link open until an InstaPrint printer can have printed its buffer.

Copyright 2026 Daniel Banecki (TiMini-Print).
Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.

Adapted from TiMini-Print commit ``361af97b7559fd7c8f77323b66ccd6a9388b6b44``.
See NOTICE for attribution.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ...protocol.job import ProtocolJob
from .base import RuntimeController, RuntimeSessionApi

# These printers drop what they have not printed when the link closes, and do
# not report completion. The figures come from TiMini-Print's CTP500BL tests.
_PRINTER_BUFFER_BYTES = 12 * 1024
_DRAIN_BYTES_PER_SEC = 2 * 1024
_DRAIN_MARGIN_SEC = 1.0


class InstaPrintRuntimeController(RuntimeController):
    def __init__(self) -> None:
        self._pending_bytes = 0

    @asynccontextmanager
    async def job_scope(
        self, session: RuntimeSessionApi, job: ProtocolJob, *, timeout: float
    ) -> AsyncIterator[None]:
        _ = session, timeout
        # Only the last page waits, so earlier pages add to the same wait.
        self._pending_bytes = min(
            _PRINTER_BUFFER_BYTES, self._pending_bytes + len(job.payload)
        )
        yield

    async def wait_for_completion(
        self, session: RuntimeSessionApi, *, timeout: float
    ) -> None:
        _ = timeout
        if not self._pending_bytes:
            return
        seconds = self._pending_bytes / _DRAIN_BYTES_PER_SEC + _DRAIN_MARGIN_SEC
        self._pending_bytes = 0
        session.report_debug(f"Holding the link {seconds:.1f} s while the label prints")
        await asyncio.sleep(seconds)
