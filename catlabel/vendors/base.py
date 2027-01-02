import asyncio
import logging
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import replace

from fastapi import HTTPException
from PIL import Image

from .. import reporting
from ..core.resource_limits import (
    MAX_PRINT_JOBS,
    ResourceLimitError,
    validate_image_budget,
)
from ..devices import BleTransportProfile
from ..transport.bluetooth import DeviceInfo, DeviceTransport

logger = logging.getLogger(__name__)

_CONNECT_TRIES = 3
_CONNECT_RETRY_WINDOW_SEC = 10.0


class BasePrinterClient(ABC):
    def __init__(self, device, hardware_info: dict, printer_profile, settings):
        self.device = device
        self.hardware_info = hardware_info
        self.printer_profile = printer_profile
        self.settings = settings
        self.last_error = None
        self._warnings = reporting.WarningListSink()
        self.reporter = reporting.Reporter(
            (reporting.LoggingSink(logger), self._warnings)
        )

    @property
    def warnings(self) -> list[str]:
        """What the printer or its driver warned about during this print."""
        return self._warnings.warnings

    def connection_attempts(
        self, *order: DeviceTransport, ble_profile: BleTransportProfile | None = None
    ) -> list[DeviceInfo]:
        """Return the connections to try, in the order that this model prefers."""
        attempts = [
            # Classic connections follow the pause messages that it describes as well.
            replace(item, ble_profile=ble_profile)
            for item in self.device.connections(order)
        ]
        if not attempts:
            raise HTTPException(
                status_code=503,
                detail=(
                    "This model prints over Classic Bluetooth, and the scan did not "
                    "find the printer there. Pair it in the computer's Bluetooth "
                    "settings, then scan again."
                    if order[0] is DeviceTransport.CLASSIC
                    else "This model prints over Bluetooth LE, and the scan did not "
                    "find the printer there. Scan again close to the printer."
                ),
            )
        return attempts

    async def connection_tries(self) -> AsyncIterator[int]:
        """Count the tries to connect, with a pause between them.

        Links fail at random, so a quick failure is worth another try. A printer that
        is switched off uses up the whole time limit, and would again.
        """
        started = time.monotonic()
        for number in range(1, _CONNECT_TRIES + 1):
            yield number
            if time.monotonic() - started > _CONNECT_RETRY_WINDOW_SEC:
                return
            if number < _CONNECT_TRIES:
                await asyncio.sleep(1.5)

    @abstractmethod
    async def connect(self) -> bool:
        """Establishes connection to the physical printer."""
        raise NotImplementedError

    @abstractmethod
    async def disconnect(self) -> None:
        """Gracefully tears down connection."""
        raise NotImplementedError

    def validate_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
    ) -> int:
        """Validate source image count and aggregate pixel allocation."""
        image_count = len(images)
        if image_count > MAX_PRINT_JOBS:
            raise ResourceLimitError(
                f"At most {MAX_PRINT_JOBS} label images are allowed."
            )

        pixels = 0
        for image in images:
            pixels = validate_image_budget(image.width, image.height, pixels)
        return image_count

    @abstractmethod
    async def print_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
        dither: bool = True,
    ) -> None:
        """Slices/pads the images based on hardware constraints and sends them."""
        raise NotImplementedError
