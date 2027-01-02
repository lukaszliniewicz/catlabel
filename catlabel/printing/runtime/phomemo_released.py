"""Passive status checks and estimated pacing for released Phomemo recipes.

Copyright 2026 Daniel Banecki (TiMini-Print).
Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.

Ordinary M02/M02S/M02X/T02 status handling and estimated page timings are
adapted from TiMini-Print commit ``7be93f549597fe7e82ef67e3102c6233aa875f28``.
See NOTICE for attribution. These timings do not confirm physical completion.
"""

from __future__ import annotations

import asyncio
import math
import threading
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from typing import Protocol

from ...core.resource_limits import MAX_DIMENSION
from ...protocol.families.phomemo_replies import PhomemoReplyDecoder
from ...protocol.status import PrinterStatusCode
from ..errors import PrinterNotReadyError
from .base import RuntimeController, RuntimeSessionApi

_MAX_PAGE_DELAY_SEC = MAX_DIMENSION * 0.01375
# Ask for the cover and the paper. Not every model answers.
_STATE_QUERIES = ((b"\x1f\x11\x12", 0x05), (b"\x1f\x11\x11", 0x06))
_STATE_REPLY_SEC = 0.5


class PhomemoPacingTransport(Protocol):
    """The notification wait surface used to drive estimated pacing."""

    def can_wait_for_notification(self) -> bool: ...

    async def wait_for_notification(
        self,
        label: str,
        match: Callable[[bytes], bool],
        *,
        timeout: float,
        required: bool = True,
    ) -> bytes | None: ...


class PhomemoReleasedStatus(RuntimeController):
    """Observe unsolicited Phomemo statuses without claiming print completion."""

    def __init__(self) -> None:
        self._decoder = PhomemoReplyDecoder()
        self._lock = threading.RLock()
        self._cover_open = False
        self._paper_out = False
        self._overheated = False
        self._sequence = 0
        self._observing = False
        self._closed = False
        self._active = False
        self._start_offset = 0
        self._error: RuntimeError | None = None
        self._answered: set[int] = set()

    @property
    def observing(self) -> bool:
        with self._lock:
            return self._observing and not self._closed

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def active(self) -> bool:
        with self._lock:
            return self._active

    def mark_native_observing(self) -> None:
        """Record that the client installed the native Classic callback."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Phomemo status controller is closed")
            self._observing = True

    async def initialize_connection(
        self,
        session: RuntimeSessionApi,
        *,
        mtu_size: int,
        timeout: float,
    ) -> None:
        _ = mtu_size, timeout
        with self._lock:
            self._observing = not self._closed and session.can_wait_for_notification()

    def handle_notification(
        self,
        session: RuntimeSessionApi,
        payload: bytes,
    ) -> None:
        _ = session
        self.receive(payload)

    def receive(self, payload: bytes) -> None:
        """Accept bytes from a passive callback, including foreign reader threads."""
        with self._lock:
            if self._closed:
                return
            for reply in self._decoder.feed_with_offsets(payload):
                self._sequence += 1
                self._record_reply(reply.frame, reply.start_offset)

    async def query(
        self,
        transport: PhomemoPacingTransport,
        send: Callable[[bytes], Awaitable[None]],
    ) -> None:
        """Learn of an open cover or an empty roll before any label is sent."""
        try:
            await self._ask_for_state(transport, send)
        except ConnectionError:
            try:
                self.raise_if_not_ready()
            except PrinterNotReadyError:
                return  # The job reports what the printer said before it left.
            raise

    async def _ask_for_state(
        self,
        transport: PhomemoPacingTransport,
        send: Callable[[bytes], Awaitable[None]],
    ) -> None:
        for command, opcode in _STATE_QUERIES:
            self._answered.discard(opcode)
            await send(command)
            deadline = time.monotonic() + _STATE_REPLY_SEC
            while opcode not in self._answered:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                # A BLE connection delivers replies only while it is in use.
                # Classic Bluetooth has a reader of its own.
                if transport.can_wait_for_notification():
                    with suppress(TimeoutError):
                        await transport.wait_for_notification(
                            "Phomemo state",
                            lambda _payload, opcode=opcode: opcode in self._answered,
                            timeout=min(0.1, remaining),
                            required=False,
                        )
                if opcode not in self._answered:
                    await asyncio.sleep(0.02)

    def _record_reply(self, frame: bytes, start_offset: int) -> None:
        opcode, value = frame[:2]
        self._answered.add(opcode)
        if opcode == 0x05 and value in (0x98, 0x99):
            self._cover_open = value == 0x99
            if value == 0x99:
                self._record_active_fault(
                    start_offset, "Phomemo cover opened", PrinterStatusCode.COVER_OPEN
                )
        elif opcode == 0x06:
            self._paper_out = value == 0x88
            if self._paper_out:
                self._record_active_fault(
                    start_offset,
                    "Phomemo ran out of paper",
                    PrinterStatusCode.PAPER_OUT,
                )
        elif opcode == 0x03 and value in (0xA8, 0xA9):
            self._overheated = value == 0xA9
            if value == 0xA9:
                self._record_active_fault(
                    start_offset,
                    "Phomemo print head overheated",
                    PrinterStatusCode.OVERHEATED,
                )

        if not self._active or start_offset < self._start_offset:
            return
        if opcode == 0x0B and value == 0xB8:
            self._set_job_error(RuntimeError("Phomemo cancelled the active print job"))
        elif opcode == 0x0F and value != 0x0C:
            self._set_job_error(
                PrinterNotReadyError(
                    f"Phomemo reported print failure (status=0x{value:02x})",
                    PrinterStatusCode.PRINTER_ERROR,
                )
            )

    def _record_active_fault(
        self, start_offset: int, message: str, reason: PrinterStatusCode
    ) -> None:
        if self._active and start_offset >= self._start_offset:
            self._set_job_error(PrinterNotReadyError(message, reason))

    def _set_job_error(self, error: RuntimeError) -> None:
        if self._error is None:
            self._error = error

    def _raise_if_not_ready_locked(self) -> None:
        if self._error is not None:
            raise self._error
        if self._closed:
            raise RuntimeError("Phomemo status connection is closed")
        if self._cover_open:
            raise PrinterNotReadyError(
                "Phomemo cover is open", PrinterStatusCode.COVER_OPEN
            )
        if self._paper_out:
            raise PrinterNotReadyError(
                "Phomemo is out of paper", PrinterStatusCode.PAPER_OUT
            )
        if self._overheated:
            raise PrinterNotReadyError(
                "Phomemo print head is overheated", PrinterStatusCode.OVERHEATED
            )

    def raise_if_not_ready(self) -> None:
        with self._lock:
            self._raise_if_not_ready_locked()

    @asynccontextmanager
    async def released_job_scope(self) -> AsyncGenerator[None, None]:
        """Fence active-job replies and check status before and after its writes."""
        with self._lock:
            if self._active:
                raise RuntimeError("Phomemo already has an active released job")
            self._error = None
            try:
                self._raise_if_not_ready_locked()
            except PrinterNotReadyError as exc:
                exc.delivery_uncertain = False  # No label has been sent yet.
                raise
            self._start_offset = self._decoder.received_byte_count
            self._active = True
        try:
            yield
            self.raise_if_not_ready()
        finally:
            with self._lock:
                self._active = False

    async def pace(
        self,
        transport: PhomemoPacingTransport,
        delay_sec: float,
    ) -> None:
        """Wait the recipe's estimated page time while observing passive status."""
        if (
            not math.isfinite(delay_sec)
            or delay_sec < 0
            or delay_sec > _MAX_PAGE_DELAY_SEC
        ):
            raise ValueError(
                f"Phomemo page delay must be finite and between 0 and {_MAX_PAGE_DELAY_SEC} seconds"
            )

        self.raise_if_not_ready()
        deadline = time.monotonic() + delay_sec
        while True:
            self.raise_if_not_ready()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break

            with self._lock:
                observing = self._observing and not self._closed
                sequence = self._sequence
            if observing and transport.can_wait_for_notification():
                timeout = min(1.0, remaining)
                wait_started = time.monotonic()
                with suppress(TimeoutError):
                    await transport.wait_for_notification(
                        "Phomemo pacing",
                        lambda _payload, observed=sequence: self._sequence_changed(
                            observed
                        ),
                        timeout=timeout,
                        required=False,
                    )
                # A transport that lost its passive route may return or time
                # out immediately despite ``required=False``. Avoid spinning
                # unless a callback already advanced the frame sequence.
                if (
                    not self._sequence_changed(sequence)
                    and time.monotonic() - wait_started < timeout * 0.5
                    and time.monotonic() < deadline
                ):
                    await asyncio.sleep(min(0.1, max(0.0, deadline - time.monotonic())))
            else:
                await asyncio.sleep(min(0.1, remaining))
            self.raise_if_not_ready()

        self.raise_if_not_ready()

    def _sequence_changed(self, sequence: int) -> bool:
        with self._lock:
            return self._sequence != sequence

    async def stop(self, session: RuntimeSessionApi) -> None:
        _ = session
        self.abort()

    def abort(self) -> None:
        """Close observation and preserve a stop error for any active job."""
        with self._lock:
            if self._active and self._error is None:
                self._error = RuntimeError(
                    "Phomemo connection closed during the active print job"
                )
            self._observing = False
            self._closed = True
