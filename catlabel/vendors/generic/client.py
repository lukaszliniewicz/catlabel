import asyncio
import threading
from collections.abc import Iterable, Mapping
from contextlib import closing
from typing import Any

from fastapi import HTTPException
from PIL import Image

from ... import reporting
from ...core.threads import run_in_thread
from ...devices import get_ble_transport_profile
from ...printing import build_raster_job, send_prepared_job
from ...printing.errors import before_printing, mark_delivery
from ...printing.job_spool import ProtocolJobSpool
from ...printing.runtime.base import PreparedRuntimeContext, RuntimeController
from ...printing.runtime.factory import runtime_controller_for_device
from ...printing.runtime.session import RuntimeConnectionSession
from ...protocol.families import get_protocol_behavior
from ...protocol.family import ProtocolFamily
from ...protocol.job import ProtocolJob
from ...protocol.types import ImageEncoding, ImagePipelineConfig, PaperMode
from ...raster import PixelFormat, RasterSet
from ...rendering.paper_layout import (
    PaperImageLayout,
    iter_prepared_paper_images,
    plan_image_layout,
)
from ...rendering.renderer import image_to_raster
from ...transport.bluetooth import DeviceInfo, SppBackend
from ...transport.bluetooth.types import DeviceTransport
from ..base import BasePrinterClient
from .models import PaperPreset, PrinterModel, PrinterModelRegistry


def _image_density_levels(model) -> Mapping[str, object] | None:
    density = getattr(model, "runtime_density", None) or getattr(
        model, "profile_density", None
    )
    if not isinstance(density, Mapping):
        return None
    image = density.get("image")
    return image if isinstance(image, Mapping) else None


def _blackening_level_for_density(
    density: int,
    levels: Mapping[str, object] | None,
) -> int:
    """Map a raw V5G density override back to upstream's five levels."""

    if levels is None:
        low, middle, high = 50, 100, 150
    else:
        low = _density_level_value(levels, "low", 50)
        middle = _density_level_value(levels, "middle", low)
        high = _density_level_value(levels, "high", middle)

    value = int(density)
    if value == middle:
        return 3
    if value < middle:
        return 1 if value <= low else 2
    return 5 if value >= high else 4


def _density_level_value(
    levels: Mapping[str, object],
    name: str,
    default: int,
) -> int:
    value = levels.get(name, default)
    if not isinstance(value, (int, float, str, bytes, bytearray)):
        raise ValueError(
            f"Invalid image density level {name!r}: expected a numeric value"
        )
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(
            f"Invalid image density level {name!r}: {value!r} is not an integer"
        ) from exc


def _chosen_density(capability: Mapping[str, Any], saved: int | None) -> int | None:
    """Return the saved density if it fits this printer, otherwise the default.

    Older versions stored a heat of several thousand in the same setting.
    """
    lowest, highest = capability.get("min", 1), capability.get("max", 5)
    if capability.get("scale") == "raw" and saved:
        return max(lowest, min(saved, highest))
    if saved is not None and lowest <= saved <= highest:
        return saved
    return capability.get("default")


class _GenericBackendConnection:
    """Expose SppBackend through the printing runtime connection contract."""

    def __init__(
        self,
        backend: SppBackend,
        *,
        chunk_size: int,
        delay_ms: int,
        reporter: reporting.Reporter = reporting.DUMMY_REPORTER,
    ) -> None:
        self._backend = backend
        self._reporter = reporter
        self._chunk_size = chunk_size
        self._delay_ms = delay_ms
        self._controller: RuntimeController | None = None
        self._session: RuntimeConnectionSession | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: int | None = None
        self._initialized = False

    @property
    def notify_started(self) -> bool:
        checker = getattr(self._backend, "can_receive_passively", None)
        return bool(checker()) if callable(checker) else False

    async def attach_runtime_controller(
        self, controller, *, timeout: float = 1.0
    ) -> None:
        if not self.notify_started:
            # BLE owns its runtime lifecycle; platform wrappers retain their
            # existing optional attachment route.
            await self._backend.attach_runtime_controller(controller, timeout=timeout)
            return
        if controller is not self._controller:
            controller.adopt_previous(self._controller)
            self._controller = controller
            self._initialized = False
        if self._initialized:
            return
        self._loop = asyncio.get_running_loop()
        self._loop_thread = threading.get_ident()
        session = RuntimeConnectionSession(self, reporter=self._reporter)
        self._session = session
        self._backend.register_notify_callback(self._handle_classic_notification)
        register_write_check = getattr(
            self._backend, "register_before_write_callback", None
        )
        if callable(register_write_check):
            register_write_check(self._handle_classic_before_write)
        try:
            await controller.initialize_connection(
                session, mtu_size=self._chunk_size, timeout=timeout
            )
            await controller.after_initialize(session, timeout=timeout)
        except BaseException:
            try:
                await self.stop_runtime_controller()
            except Exception as cleanup_error:
                self._reporter.debug(short="Runtime cleanup", detail=str(cleanup_error))
            raise
        self._initialized = True

    def _handle_classic_notification(self, payload: bytes) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            raise RuntimeError("Classic runtime event loop is unavailable")
        if threading.get_ident() == self._loop_thread:
            self._dispatch_classic_notification(payload)
            return

        async def dispatch() -> None:
            self._dispatch_classic_notification(payload)

        # The reader must process flow state before evaluating reply waiters.
        # Running controllers on their owning loop also keeps their tasks safe.
        pending = asyncio.run_coroutine_threadsafe(dispatch(), loop)
        try:
            pending.result(timeout=10.0)
        except BaseException:
            pending.cancel()
            raise

    def _dispatch_classic_notification(self, payload: bytes) -> None:
        controller, session = self._controller, self._session
        if controller is not None and session is not None:
            controller.handle_notification(session, payload)

    def _handle_classic_before_write(self, size: int, timeout: float) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            raise RuntimeError("Classic runtime event loop is unavailable before write")
        if threading.get_ident() == self._loop_thread:
            raise RuntimeError("Classic write permission requires the transport worker")

        async def check() -> None:
            controller, session = self._controller, self._session
            if controller is None or session is None:
                raise RuntimeError("Classic runtime detached before write")
            await controller.before_write(session, size=size, timeout=timeout)

        pending = asyncio.run_coroutine_threadsafe(check(), loop)
        try:
            pending.result(timeout=timeout)
        except BaseException:
            pending.cancel()
            raise

    async def stop_runtime_controller(self) -> None:
        self._backend.register_notify_callback(None)
        register_write_check = getattr(
            self._backend, "register_before_write_callback", None
        )
        if callable(register_write_check):
            register_write_check(None)
        controller, session = self._controller, self._session
        self._controller = None
        self._session = None
        self._loop = None
        self._loop_thread = None
        self._initialized = False
        if controller is not None and session is not None:
            await controller.stop(session)

    def set_flow_paused(self, paused: bool, *, payload: bytes = b"") -> None:
        self._backend.set_flow_paused(paused, payload=payload)

    async def hold(self, seconds: float) -> None:
        await self._backend.hold(seconds)

    def can_send_control_packet(self) -> bool:
        checker = getattr(self._backend, "can_send_control_packet", None)
        return bool(checker()) if callable(checker) else False

    def can_send_bulk_payload(self) -> bool:
        checker = getattr(self._backend, "can_send_bulk_payload", None)
        return bool(checker()) if callable(checker) else False

    def can_query_control_packet(self) -> bool:
        checker = getattr(self._backend, "can_query_control_packet", None)
        return bool(checker()) if callable(checker) else False

    def can_wait_for_notification(self) -> bool:
        checker = getattr(self._backend, "can_wait_for_notification", None)
        return bool(checker()) if callable(checker) else False

    def can_send_control_packet_wait_notification(self) -> bool:
        checker = getattr(
            self._backend, "can_send_control_packet_wait_notification", None
        )
        return bool(checker()) if callable(checker) else False

    async def send_control_packet(self, packet: bytes, *, timeout: float = 1.0) -> bool:
        return await self._backend.send_control_packet(packet, timeout=timeout)

    async def send_bulk_payload(self, data: bytes, *, timeout: float = 1.0) -> bool:
        return await self._backend.send_bulk_payload(data, timeout=timeout)

    async def query_control_packet(self, packet: bytes, **kwargs):
        return await self._backend.query_control_packet(packet, **kwargs)

    async def wait_for_notification(self, label, match, **kwargs):
        return await self._backend.wait_for_notification(label, match, **kwargs)

    async def send_control_packet_wait_notification(self, packet: bytes, **kwargs):
        return await self._backend.send_control_packet_wait_notification(
            packet, **kwargs
        )

    async def send_standard_payload(self, data: bytes) -> None:
        controller, session = self._controller, self._session
        if controller is not None and session is not None:
            controller.on_standard_send_started(session)
            data = controller.prepare_standard_payload(session, data)
            controller.track_outgoing_query_status(session, data)
        try:
            await self._backend.write(
                data,
                chunk_size=self._chunk_size,
                delay_ms=self._delay_ms,
            )
        finally:
            if controller is not None and session is not None:
                controller.on_standard_send_finished(session)

    async def send(self, job: ProtocolJob) -> None:
        if job.steps:
            raise RuntimeError(
                "Interactive jobs must be executed by the printing layer"
            )
        await self.send_standard_payload(job.payload)


class GenericClient(BasePrinterClient):
    def __init__(self, device, hardware_info, printer_profile, settings):
        super().__init__(device, hardware_info, printer_profile, settings)
        self.backend = SppBackend(self.reporter)
        self.registry = PrinterModelRegistry.load()
        self.model_match = None
        if not getattr(device, "model", None):
            self.model_match = self.registry.detect_with_origin(
                getattr(device, "name", ""),
                getattr(device, "address", None),
                manufacturer_data=getattr(device, "manufacturer_data", None),
            )

        model: PrinterModel | None = (
            getattr(device, "model", None)
            or (self.model_match.model if self.model_match else None)
            or self.registry.get(str(hardware_info.get("model_id") or ""))
            or self.registry.get("GT01")
        )
        if model is None:
            raise HTTPException(500, detail="Unable to resolve printer model.")
        self.model = model
        self._runtime_context = PreparedRuntimeContext()
        self._runtime_connection: _GenericBackendConnection | None = None

    def _effective_protocol_family(self):
        if self.model_match is not None:
            return self.model_match.protocol_family
        value = self.hardware_info.get("protocol_family") or getattr(
            self.model, "protocol_family", None
        )
        try:
            return ProtocolFamily.from_value(value)
        except Exception:
            return getattr(self.model, "protocol_family", ProtocolFamily.LEGACY)

    def _effective_protocol_variant(self):
        if self.model_match is not None and self.model_match.protocol_variant:
            return self.model_match.protocol_variant
        return self.hardware_info.get("protocol_variant") or getattr(
            self.model, "protocol_variant", None
        )

    def _effective_image_pipeline(self):
        if self.model_match is not None and self.model_match.image_pipeline is not None:
            return self.model_match.image_pipeline
        return self.model.image_pipeline

    def _selected_paper(self):
        papers = self.model.paper_presets
        chosen = getattr(self.printer_profile, "paper_preset", None)
        mode = getattr(self.printer_profile, "paper_mode", None)
        return next(
            (paper for paper in papers if chosen and paper.key == chosen),
            next(
                (paper for paper in papers if mode and paper.paper_mode == mode),
                self.model.paper_preset(),
            ),
        )

    def _paper_image_layout(self) -> PaperImageLayout:
        preset = self._selected_paper()
        return PaperImageLayout(
            render_width_px=preset.render_width_px,
            render_height_px=preset.render_height_px,
            rotation_degrees=preset.rotation_degrees,
        )

    def validate_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
    ) -> int:
        super().validate_images(images, split_mode)
        return len(
            plan_image_layout(images, self._paper_image_layout(), split_mode=split_mode)
        )

    async def connect(self) -> bool:
        attempts = []
        prefer_spp = getattr(self.model, "use_spp", False)
        family = self._effective_protocol_family()
        variant = self._effective_protocol_variant()
        if family.value == "funny_lx":
            # Funny LX cannot operate without its BLE notification endpoint.
            ordered = [DeviceTransport.BLE]
        elif family is ProtocolFamily.LUCK_NORMAL and variant in {
            "lujiang_normal",
            "lujiang_normal_h",
        }:
            # Lujiang request/reply is socket based; the BLE adapter has no
            # read characteristic for these models.
            ordered = [DeviceTransport.CLASSIC]
        else:
            ordered = (
                [DeviceTransport.CLASSIC, DeviceTransport.BLE]
                if prefer_spp
                else [DeviceTransport.BLE, DeviceTransport.CLASSIC]
            )

        for transport in ordered:
            attempts.append(
                DeviceInfo(
                    name=getattr(self.device, "name", "Unknown"),
                    address=self.device.address,
                    paired=getattr(self.device, "paired", None),
                    transport=transport,
                    ble_profile=(
                        get_ble_transport_profile(self._effective_protocol_family())
                        if self.model
                        else None
                    ),
                )
            )

        if not attempts:
            raise HTTPException(
                status_code=500, detail="No valid connection endpoints found."
            )

        self.last_error = None
        async for _ in self.connection_tries():
            if family is ProtocolFamily.PHOMEMO_ESC:
                # Native/custom Classic bridges differ in passive observation.
                # A connected bridge without replies must not hide a capable BLE
                # fallback, and cannot safely advance a PrintMaster page.
                for attempt in attempts:
                    try:
                        await self.backend.connect_attempts([attempt])
                        if not self.backend.can_wait_for_notification():
                            raise RuntimeError(
                                "PrintMaster transport has no completion observer"
                            )
                        return True
                    except Exception as exc:
                        self.last_error = exc
                        await self.backend.disconnect()
                continue
            try:
                await self.backend.connect_attempts(attempts)
                return True
            except Exception as exc:
                self.last_error = exc
                await self.backend.disconnect()

        return False

    async def disconnect(self) -> None:
        connection = self._runtime_connection
        self._runtime_connection = None
        try:
            if connection is not None:
                await connection.stop_runtime_controller()
        finally:
            await self.backend.disconnect()

    async def print_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
        dither: bool = True,
    ) -> None:
        total_images = self.validate_images(images, split_mode)
        selected_paper = self._selected_paper()
        with closing(
            iter_prepared_paper_images(
                images, self._paper_image_layout(), split_mode=split_mode
            )
        ) as final_images:
            await self._print_prepared_images(
                final_images,
                selected_paper,
                dither=dither,
                total_images=total_images,
            )

    def _darkness(
        self, caps: Mapping[str, Any], protocol_family: ProtocolFamily
    ) -> tuple[int, int, int | None]:
        """Return the level from 1 to 5, the heat and the density to print with."""
        saved = self.printer_profile.energy if self.printer_profile else None
        heat = caps.get("energy") or {}
        if heat.get("available"):  # An unknown printer, so nothing maps to levels.
            chosen = saved or self.settings.energy or heat["default"]
            return 3, max(heat["min"], min(int(chosen), heat["max"])), None

        density = _chosen_density(caps.get("density") or {}, saved)
        if protocol_family is ProtocolFamily.V5G and density is not None:
            level = _blackening_level_for_density(
                density, _image_density_levels(self.model)
            )
            return level, self.model.heat_at(level), density
        level = 3 if density is None else density
        if get_protocol_behavior(protocol_family).print_controls is not None:
            density = self.model.density_at(level)
        return level, self.model.heat_at(level), density

    async def _print_prepared_images(
        self,
        final_images: Iterable[Image.Image],
        selected_paper: PaperPreset,
        *,
        dither: bool,
        total_images: int,
    ) -> None:
        with ProtocolJobSpool() as jobs:
            # Every label is ready before the first one is sent.
            with before_printing():
                connection, runtime_context = await self._encode_labels(
                    jobs,
                    final_images,
                    selected_paper,
                    dither=dither,
                    total_images=total_images,
                )
            await self._send_labels(jobs, connection, runtime_context, total_images)

    async def _encode_labels(
        self,
        jobs: ProtocolJobSpool,
        images: Iterable[Image.Image],
        selected_paper: PaperPreset,
        *,
        dither: bool,
        total_images: int,
    ) -> tuple[_GenericBackendConnection, PreparedRuntimeContext]:
        pipeline_config = self._effective_image_pipeline()
        protocol_family = self._effective_protocol_family()
        protocol_variant = self._effective_protocol_variant()

        hardware_default_speed = int(
            self.hardware_info.get(
                "default_speed", getattr(self.model, "img_print_speed", 0)
            )
            or 0
        )
        caps = self.hardware_info.get("capabilities") or {}
        max_allowed_speed = max(
            1,
            int(
                self.hardware_info.get("max_speed", max(hardware_default_speed, 1))
                or max(hardware_default_speed, 1)
            ),
        )

        resolved_speed = (
            self.printer_profile.speed
            if self.printer_profile and self.printer_profile.speed not in (None, 0)
            else (
                self.settings.speed
                if self.settings.speed > 0
                else hardware_default_speed
            )
        )
        use_speed = max(0, min(int(resolved_speed or 0), max_allowed_speed))
        if protocol_family is ProtocolFamily.PHOMEMO_ESC:
            # Cat-printer global speeds have no model-backed meaning here.
            use_speed = 0
        use_blackening, use_energy, use_density = self._darkness(caps, protocol_family)
        use_feed = (
            self.printer_profile.feed_lines
            if self.printer_profile and self.printer_profile.feed_lines is not None
            else self.settings.feed_lines
        )

        delay_ms = getattr(
            self.model, "interval_ms", getattr(self.model, "delay_ms", 4)
        )
        try:
            delay_ms = int(delay_ms or 4)
        except (TypeError, ValueError):
            delay_ms = 4

        try:
            mtu = int(getattr(self.model, "img_mtu", 128) or 128)
        except (TypeError, ValueError):
            mtu = 128
        if mtu <= 0:
            mtu = 128

        runtime_controller = runtime_controller_for_device(
            self.model,
            protocol_family=protocol_family,
            bluetooth_address=getattr(self.device, "address", ""),
        )

        connection = self._runtime_connection
        if connection is None:
            connection = _GenericBackendConnection(
                self.backend,
                chunk_size=mtu,
                delay_ms=delay_ms,
                reporter=self.reporter,
            )
            self._runtime_connection = connection
        runtime_context = PreparedRuntimeContext(runtime_controller=runtime_controller)
        if runtime_controller is not None:
            runtime_session = RuntimeConnectionSession(
                connection,
                reporter=self.reporter,
            )
            await runtime_session.attach_runtime_controller(
                runtime_controller, timeout=1.0
            )
            await runtime_controller.probe_capabilities(runtime_session, timeout=1.0)
            runtime_context = PreparedRuntimeContext(
                runtime_controller=runtime_controller,
                capabilities=runtime_controller.runtime_capabilities(),
            )
        self._runtime_context = runtime_context
        runtime_caps = runtime_context.capabilities
        controls = runtime_caps.print_controls if runtime_caps is not None else None
        if controls is not None:
            # Resolve from the saved override, before the static catalog clamp.
            # These firmware ranges belong to this connection, not the catalog.
            density_override = (
                self.printer_profile.energy if self.printer_profile else None
            )
            density_range = controls.density
            use_density = max(
                density_range.low,
                min(
                    density_range.default
                    if density_override is None
                    else int(density_override),
                    density_range.high,
                ),
            )
            use_blackening = use_density
            speed_range = controls.speed
            if speed_range is None:
                use_speed = 0
            else:
                speed_override = (
                    self.printer_profile.speed if self.printer_profile else None
                )
                use_speed = max(
                    speed_range.low,
                    min(
                        speed_range.default
                        if speed_override in (None, 0)
                        else int(speed_override),
                        speed_range.high,
                    ),
                )
        if (
            runtime_context.capabilities is not None
            and runtime_context.capabilities.supports_gray is False
            and pipeline_config.encoding is ImageEncoding.LUCK_NORMAL_GRAY
        ):
            pipeline_config = ImagePipelineConfig(
                formats=(PixelFormat.BW1,),
                encoding=ImageEncoding.LUCK_NORMAL_RAW,
            )

        paper_mode = (
            PaperMode(selected_paper.paper_mode) if selected_paper.paper_mode else None
        )
        pages = enumerate(images, start=1)

        def encode_next() -> bool:
            page = next(pages, None)
            if page is None:
                return False
            page_index, image = page
            try:
                raster = image_to_raster(
                    image, pipeline_config.default_format, dither=dither
                )
                jobs.append(
                    build_raster_job(
                        model=self.model,
                        raster_set=RasterSet.from_single(raster),
                        is_text=False,
                        speed=use_speed,
                        energy=use_energy,
                        density=use_density,
                        blackening=use_blackening,
                        feed_padding=use_feed,
                        image_pipeline=pipeline_config,
                        paper_mode=paper_mode,
                        paper_width_pixels=selected_paper.paper_width_px,
                        page_index=page_index,
                        page_count=total_images,
                        left_padding_pixels=selected_paper.left_padding_px,
                        a4_sheet_max_height=selected_paper.max_height_px,
                        protocol_family=protocol_family,
                        protocol_variant=protocol_variant,
                        runtime_capabilities=runtime_context.capabilities,
                    )
                )
            finally:
                image.close()
            return True

        # A label can take 0.1 s, and the printer's replies must still be handled.
        while await run_in_thread(encode_next):
            pass
        return connection, runtime_context

    async def _send_labels(
        self,
        jobs: ProtocolJobSpool,
        connection: _GenericBackendConnection,
        runtime_context: PreparedRuntimeContext,
        total_images: int,
    ) -> None:
        is_phomemo = self._effective_protocol_family() is ProtocolFamily.PHOMEMO_ESC
        for index, job in enumerate(jobs):
            is_last = index == total_images - 1
            # Completion is only needed after the final page; intermediate
            # pages keep the connection and runtime state live.
            if not is_last and job.wait_for_completion and not is_phomemo:
                job = ProtocolJob(payload=job.payload, steps=job.steps)
            try:
                await send_prepared_job(
                    self.model,
                    connection,
                    job,
                    timeout=1.0,
                    reporter=self.reporter,
                    runtime_context=runtime_context,
                )
            except Exception as exc:
                if index > 0:  # Earlier labels may be printed, whatever became of this.
                    mark_delivery(exc, uncertain=True)
                raise
            if not is_last and not is_phomemo:
                await asyncio.sleep(1.5)
