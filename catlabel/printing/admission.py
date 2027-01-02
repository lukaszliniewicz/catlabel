"""Single-process admission control for printer jobs."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from threading import Lock

from ..devices.address import canonical_device_address


class DeviceBusyError(RuntimeError):
    """Raised when another job already owns a printer address."""

    def __init__(self, address: str) -> None:
        self.address = address
        super().__init__(f"Printer {address!r} is already claimed")


class DeviceAdmission:
    """Track active device claims in this process without queuing contenders."""

    def __init__(self) -> None:
        self._claimed_addresses: set[str] = set()
        self._lock = Lock()

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return bool(self._claimed_addresses)

    @asynccontextmanager
    async def claim(self, address: str) -> AsyncGenerator[str, None]:
        """Claim an address until the async context exits or is cancelled."""
        normalized = canonical_device_address(address)
        with self._lock:
            if normalized in self._claimed_addresses:
                raise DeviceBusyError(normalized)
            self._claimed_addresses.add(normalized)

        try:
            yield normalized
        finally:
            with self._lock:
                self._claimed_addresses.remove(normalized)


printer_admission = DeviceAdmission()
