import asyncio
from contextlib import closing, suppress
from functools import partial
from typing import NamedTuple

from PIL import Image

from ...core.resource_limits import validate_image_budget
from ...core.threads import run_in_thread
from ...devices import get_ble_transport_profile
from ...printing.errors import before_printing
from ...printing.job_spool import ProtocolJobSpool
from ...printing.runtime.phomemo_released import PhomemoReleasedStatus
from ...protocol.encoding import pack_line
from ...protocol.families.phomemo_esc_core import (
    build_released_page,
    plan_released_raster_size,
)
from ...protocol.job import ProtocolJob
from ...protocol.types import PaperMode
from ...raster import PixelFormat
from ...rendering.paper_layout import (
    PaperImageLayout,
    iter_prepared_paper_images,
    plan_image_layout,
)
from ...rendering.renderer import image_to_raster
from ...transport.bluetooth import DeviceInfo, DeviceTransport, SppBackend
from ..base import BasePrinterClient
from .protocol import (
    CMD,
    D_CMD,
    M04_CMD,
    P12_CMD,
    TSPL,
    density_to_heat_time,
)

_RELEASED_STATUS_VARIANTS = frozenset({"m02", "m02s", "m02x", "m02_pro", "t02"})
# Their recipes take a raster as wide as the label instead of the whole head.
_LABEL_WIDE_FAMILIES = frozenset({"phomemo_d", "phomemo_p12", "phomemo_m04", "tspl"})
_INVERTED_BYTES = bytes(255 - value for value in range(256))


class _PackedLabel(NamedTuple):
    data: bytes
    width_bytes: int
    height: int


class PhomemoClient(BasePrinterClient):
    def __init__(self, device, hardware_info, printer_profile, settings):
        super().__init__(device, hardware_info, printer_profile, settings)
        self.transport = SppBackend(self.reporter)
        self._released_status: PhomemoReleasedStatus | None = None

    async def connect(self) -> bool:
        if self._released_status is not None:
            await self.disconnect()
        self._released_status = None
        variant = self._released_variant()
        if variant is not None:
            plan_released_raster_size(1, 1, variant=variant)

        address = self.device.address
        ble_endpoint = getattr(self.device, "ble_endpoint", None)
        if ble_endpoint:
            address = ble_endpoint.address

        name = getattr(self.device, "name", "Phomemo Printer")
        paired = getattr(self.device, "paired", None)
        ble_attempt = DeviceInfo(
            name=name,
            address=address,
            paired=paired,
            transport=DeviceTransport.BLE,
            ble_profile=get_ble_transport_profile("phomemo_esc"),
        )
        if variant is None:
            attempts = [ble_attempt]
        else:
            classic_endpoint = getattr(self.device, "classic_endpoint", None)
            classic_address = (
                classic_endpoint.address if classic_endpoint else self.device.address
            )
            attempts = [
                DeviceInfo(
                    name=name,
                    address=classic_address,
                    paired=paired,
                    transport=DeviceTransport.CLASSIC,
                ),
                ble_attempt,
            ]

        async for _ in self.connection_tries():
            try:
                await self.transport.connect_attempts(attempts)
            except Exception as exc:
                self.last_error = exc
                await self.transport.disconnect()
            else:
                if variant in _RELEASED_STATUS_VARIANTS:
                    try:
                        await self._attach_released_status()
                    except BaseException:
                        with suppress(BaseException):
                            await self.transport.disconnect()
                        raise
                return True
        return False

    async def disconnect(self) -> None:
        status = self._released_status
        self._released_status = None
        if status is None:
            await self.transport.disconnect()
            return

        try:
            if self.transport.can_receive_passively():
                self.transport.register_notify_callback(None)
        finally:
            try:
                status.abort()
            finally:
                await self.transport.disconnect()

    async def _attach_released_status(self) -> None:
        status = PhomemoReleasedStatus()
        try:
            if self.transport.can_receive_passively():
                self.transport.register_notify_callback(status.receive)
                status.mark_native_observing()
            elif (
                self.transport.can_attach_runtime_controller()
                and self.transport.can_wait_for_notification()
            ):
                await self.transport.attach_runtime_controller(status)
        except BaseException:
            with suppress(BaseException):
                if self.transport.can_receive_passively():
                    self.transport.register_notify_callback(None)
            status.abort()
            raise

        if not status.observing:
            self.reporter.warning(
                short="Phomemo status observation unavailable",
                detail=(
                    "Phomemo completion is unavailable and unverified on this "
                    "transport. Printing will continue with estimated page pacing."
                ),
            )
        else:
            await status.query(self.transport, self._send)
        self._released_status = status

    async def _send(self, data: bytes) -> None:
        await self.transport.write(data, chunk_size=128, interval_ms=20)

    def _layout(self) -> PaperImageLayout:
        return PaperImageLayout(
            render_width_px=int(self.hardware_info.get("width_px") or 384),
            fill_width=self._family() not in _LABEL_WIDE_FAMILIES,
            is_precut=self.hardware_info.get("media_type") == "pre-cut",
        )

    def _family(self) -> str:
        return str(self.hardware_info.get("protocol_family") or "").lower()

    def validate_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
    ) -> int:
        super().validate_images(images, split_mode)
        variant = self._released_variant()
        sizes = plan_image_layout(images, self._layout(), split_mode=split_mode)
        if variant is not None:
            paper_mode = self._released_paper_mode()
            pixels = 0
            for width, height in sizes:
                padded_size = plan_released_raster_size(
                    width, height, variant=variant, paper_mode=paper_mode
                )
                pixels = validate_image_budget(*padded_size, pixels)
        return len(sizes)

    def _released_variant(self) -> str | None:
        value = self.hardware_info.get("protocol_variant")
        if value is None or value == "":
            return None
        return str(value)

    def _released_paper_mode(self) -> PaperMode | None:
        value = getattr(self.printer_profile, "paper_mode", None)
        if value is None:
            return None
        if isinstance(value, PaperMode):
            return value
        aliases = {
            "continuous": PaperMode.PLAIN,
            "pre-cut": PaperMode.TAG,
        }
        text = str(value)
        if text in aliases:
            return aliases[text]
        return PaperMode(text)

    def _encode_labels(
        self, images: list[Image.Image], split_mode: bool, dither: bool
    ) -> list[_PackedLabel]:
        labels: list[_PackedLabel] = []
        layout = self._layout()
        for label in iter_prepared_paper_images(images, layout, split_mode=split_mode):
            with closing(label):
                labels.append(self._pack(label, dither=dither))
        return labels

    @staticmethod
    def _pack(image: Image.Image, *, dither: bool) -> _PackedLabel:
        raster = image_to_raster(image, PixelFormat.BW1, dither=dither)
        rows = [
            pack_line(
                list(raster.pixels[row * raster.width : (row + 1) * raster.width]),
                lsb_first=False,
            )
            for row in range(raster.height)
        ]
        return _PackedLabel(b"".join(rows), (raster.width + 7) // 8, raster.height)

    async def print_images(
        self, images: list[Image.Image], split_mode: bool = False, dither: bool = True
    ) -> None:
        label_count = self.validate_images(images, split_mode)
        variant = self._released_variant()
        if variant is not None:
            await self._print_released_images(
                images,
                label_count,
                split_mode=split_mode,
                dither=dither,
                variant=variant,
            )
            return

        profile = self.printer_profile
        saved_density = profile.energy if profile else None
        density = saved_density or self.hardware_info.get("default_energy", 6)
        density = max(1, min(density, 8))
        feed = profile.feed_lines if profile else None
        if feed is None:
            feed = 32
        feed = max(0, min(feed, 255))  # It is sent as one byte.

        family = self._family()
        is_tspl = family == "tspl"
        with before_printing():
            labels = await run_in_thread(
                partial(self._encode_labels, images, split_mode, dither and not is_tspl)
            )
        for label in labels:
            if is_tspl:
                await self._print_tspl(label, density)
            elif family == "phomemo_p12":
                await self._print_p12(label)
            elif family == "phomemo_d":
                await self._print_d_series(label, density)
            elif family == "phomemo_m04":
                await self._print_m04(label, density, feed)
            else:
                await self._print_m_series(label, density, feed)

    async def _print_released_images(
        self,
        images: list[Image.Image],
        label_count: int,
        *,
        split_mode: bool,
        dither: bool,
        variant: str,
    ) -> None:
        paper_mode = self._released_paper_mode()

        default_density = 2
        hardware_density = self.hardware_info.get("default_energy")
        if hardware_density in (None, 0):
            hardware_density = default_density
        profile_density = getattr(self.printer_profile, "energy", None)
        density = int(
            hardware_density if profile_density in (None, 0) else profile_density
        )

        hardware_feed = self.hardware_info.get("default_feed")
        if hardware_feed is None:
            hardware_feed = 0
        profile_feed = getattr(self.printer_profile, "feed_lines", None)
        feed_count = int(hardware_feed if profile_feed is None else profile_feed)

        page_delays: list[float] = []
        delay_per_line = 0.009317 if variant in {"m02s", "m02_pro"} else 0.01375
        pages = iter_prepared_paper_images(
            images, self._layout(), split_mode=split_mode
        )

        def encode_next_page(index: int) -> None:
            with closing(next(pages)) as page:
                payload = self._build_released_job(
                    page,
                    variant=variant,
                    paper_mode=paper_mode,
                    density=density,
                    feed_count=feed_count,
                    is_first_page=index == 0,
                    is_last_page=index == label_count - 1,
                    dither=dither,
                )
                spool.append(ProtocolJob(payload=payload))
                page_delays.append(page.height * delay_per_line)

        with ProtocolJobSpool() as spool, closing(pages):
            with before_printing():
                for index in range(label_count):
                    await run_in_thread(partial(encode_next_page, index))

            status = self._released_status
            if status is not None and variant in _RELEASED_STATUS_VARIANTS:
                await self._send_released_pages(spool, page_delays, status)
            else:
                await self._send_spooled_pages(spool)

    async def _send_released_pages(
        self,
        spool: ProtocolJobSpool,
        page_delays: list[float],
        status: PhomemoReleasedStatus,
    ) -> None:
        chunk_size = 64 * 1024
        async with status.released_job_scope():
            for job, delay in zip(spool, page_delays, strict=True):
                payload = job.payload
                for offset in range(0, len(payload), chunk_size):
                    status.raise_if_not_ready()
                    await self._send(payload[offset : offset + chunk_size])
                    status.raise_if_not_ready()
                await status.pace(self.transport, delay)
                del payload, job

    async def _send_spooled_pages(self, spool: ProtocolJobSpool) -> None:
        chunk_size = 64 * 1024
        buffer = bytearray()

        for job in spool:
            payload = job.payload
            offset = 0
            while offset < len(payload):
                count = min(chunk_size - len(buffer), len(payload) - offset)
                buffer.extend(payload[offset : offset + count])
                offset += count
                if len(buffer) == chunk_size:
                    await self._send(bytes(buffer))
                    buffer.clear()

        if buffer:
            await self._send(bytes(buffer))

    @staticmethod
    def _build_released_job(
        image: Image.Image,
        *,
        variant: str,
        paper_mode: PaperMode | None,
        density: int,
        feed_count: int,
        is_first_page: bool,
        is_last_page: bool,
        dither: bool,
    ) -> bytes:
        raster = image_to_raster(image, PixelFormat.BW1, dither=dither)
        return build_released_page(
            raster,
            variant=variant,
            density=density,
            paper_mode=paper_mode,
            is_first_page=is_first_page,
            is_last_page=is_last_page,
            ends_media_page=True,
            post_print_feed_count=feed_count,
        )

    async def _print_m_series(
        self, label: _PackedLabel, density: int, feed: int
    ) -> None:
        await self._send(CMD.INIT)
        await asyncio.sleep(0.1)
        await self._send(CMD.HEAT_SETTINGS(7, density_to_heat_time(density), 2))
        await asyncio.sleep(0.05)
        await self._send(CMD.RASTER_HEADER(label.width_bytes, label.height))
        await self._send(label.data)
        await asyncio.sleep(0.3)
        await self._send(CMD.FEED(feed))
        await asyncio.sleep(0.5)

    async def _print_m04(self, label: _PackedLabel, density: int, feed: int) -> None:
        m04_density = round((density / 8) * 15)
        m04_heat = round(100 + (density - 1) * 50 / 3)

        await self._send(M04_CMD.DENSITY(m04_density))
        await asyncio.sleep(0.05)
        await self._send(M04_CMD.HEAT(m04_heat))
        await asyncio.sleep(0.05)
        await self._send(M04_CMD.INIT)
        await asyncio.sleep(0.05)
        await self._send(M04_CMD.COMPRESSION(0x00))
        await asyncio.sleep(0.05)
        await self._send(M04_CMD.RASTER_HEADER(label.width_bytes, label.height))
        await self._send(label.data)
        await asyncio.sleep(0.3)

        feed_count = max(1, round(feed / 16))
        for _ in range(feed_count):
            await self._send(M04_CMD.FEED)
            await asyncio.sleep(0.05)

        await asyncio.sleep(0.5)

    async def _print_d_series(self, label: _PackedLabel, density: int) -> None:
        await self._send(CMD.HEAT_SETTINGS(7, density_to_heat_time(density), 2))
        await asyncio.sleep(0.05)
        await self._send(D_CMD.HEADER(label.width_bytes, label.height))
        await self._send(label.data)
        await asyncio.sleep(0.1)
        await self._send(D_CMD.END)

    async def _print_p12(self, label: _PackedLabel) -> None:
        for packet in P12_CMD.INIT_SEQUENCE:
            await self._send(packet)
            await asyncio.sleep(0.1)

        await self._send(P12_CMD.HEADER(label.width_bytes, label.height))
        await self._send(label.data)
        await asyncio.sleep(0.1)
        await self._send(P12_CMD.FEED)
        await asyncio.sleep(0.05)
        await self._send(P12_CMD.FEED)

    async def _print_tspl(self, label: _PackedLabel, density: int) -> None:
        label_w_mm = label.width_bytes  # At 203 dpi, 8 dots are one millimetre.
        label_h_mm = round(label.height / 8)
        tspl_density = round((density / 8) * 15)

        await self._send(TSPL.SIZE(label_w_mm, label_h_mm))
        await asyncio.sleep(0.05)
        await self._send(TSPL.GAP(3))
        await asyncio.sleep(0.05)
        await self._send(TSPL.OFFSET)
        await asyncio.sleep(0.05)
        await self._send(TSPL.DENSITY(tspl_density))
        await asyncio.sleep(0.05)
        await self._send(TSPL.SPEED(4))
        await asyncio.sleep(0.05)
        await self._send(TSPL.DIRECTION(0))
        await asyncio.sleep(0.05)
        await self._send(TSPL.CLS)
        await asyncio.sleep(0.05)
        await self._send(TSPL.BITMAP_HEADER(0, 0, label.width_bytes, label.height))
        # A set bit stays white in TSPL, and so do the padding bits of each row.
        await self._send(label.data.translate(_INVERTED_BYTES))
        await self._send(b"\r\n")
        await asyncio.sleep(0.05)
        await self._send(TSPL.PRINT(1))
        await asyncio.sleep(0.05)
        await self._send(TSPL.END)
