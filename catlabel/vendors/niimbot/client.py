import asyncio
import enum
import logging
import threading
from contextlib import closing, suppress
from dataclasses import dataclass

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from PIL import Image

from ...core.resource_limits import validate_image_budget
from ...core.threads import run_in_thread
from ...devices import get_ble_transport_profile
from ...printing.errors import PrinterNotReadyError, mark_delivery
from ...protocol.families.niimbot_core import (
    connect_result,
    encode_d_rows,
    frame,
    model_id,
    protocol_version,
)
from ...protocol.status import PrinterStatusCode
from ...protocol.types import PixelFormat
from ...rendering.paper_layout import (
    PaperImageLayout,
    plan_image_layout,
    prepare_paper_images,
)
from ...rendering.renderer import image_to_raster
from ...transport.bluetooth import DeviceTransport
from ..base import BasePrinterClient
from .recipes import (
    KNOWN_MODELS,
    MODEL_NAMES,
    RECIPES,
    VARIANTS,
    Finish,
    PrintRecipe,
    recipe_name,
)

# --- Configure robust logging for Niimbot ---
logger = logging.getLogger("NiimbotClient")
logger.setLevel(logging.DEBUG)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG)
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - [Niimbot] %(message)s")
    ch.setFormatter(formatter)
    logger.addHandler(ch)


def _whole_bytes(width: int) -> int:
    """Round a raster width up to what fills whole bytes."""
    return (width + 7) // 8 * 8


class RequestCodeEnum(enum.IntEnum):
    CONNECT = 0xC1
    GET_INFO = 64
    GET_RFID = 26
    HEARTBEAT = 220
    SET_LABEL_TYPE = 35
    SET_LABEL_DENSITY = 33
    SET_PRINT_SPEED = 2
    START_PRINT = 1
    END_PRINT = 243
    START_PAGE_PRINT = 3
    END_PAGE_PRINT = 227
    ALLOW_PRINT_CLEAR = 32
    SET_DIMENSION = 19
    SET_QUANTITY = 21
    GET_PRINT_STATUS = 163
    GET_STATUS_DATA = 0xA5


class InfoEnum(enum.IntEnum):
    DENSITY = 1
    PRINTSPEED = 2
    LABELTYPE = 3
    SOFTVERSION = 9
    BATTERY = 10
    DEVICESERIAL = 11
    HARDVERSION = 12
    MODEL_ID = 8


_STATIC_RESPONSE_CODES: dict[int, frozenset[int]] = {
    RequestCodeEnum.CONNECT: frozenset({0xC2}),
    RequestCodeEnum.HEARTBEAT: frozenset({0xDE, 0xDF, 0xDD, 0xD9}),
    RequestCodeEnum.SET_LABEL_TYPE: frozenset({0x33}),
    RequestCodeEnum.SET_LABEL_DENSITY: frozenset({0x31}),
    RequestCodeEnum.START_PRINT: frozenset({0x02}),
    RequestCodeEnum.END_PRINT: frozenset({0xF4}),
    RequestCodeEnum.START_PAGE_PRINT: frozenset({0x04}),
    RequestCodeEnum.END_PAGE_PRINT: frozenset({0xE4}),
    RequestCodeEnum.ALLOW_PRINT_CLEAR: frozenset({0x30}),
    RequestCodeEnum.SET_DIMENSION: frozenset({0x14}),
    RequestCodeEnum.SET_QUANTITY: frozenset({0x16}),
    RequestCodeEnum.GET_PRINT_STATUS: frozenset({0xB3}),
    RequestCodeEnum.GET_STATUS_DATA: frozenset({0xB5}),
}

_INFO_RESPONSE_CODES: dict[int, int] = {
    InfoEnum.DENSITY: 0x41,
    InfoEnum.PRINTSPEED: 0x42,
    InfoEnum.LABELTYPE: 0x43,
    InfoEnum.SOFTVERSION: 0x49,
    InfoEnum.BATTERY: 0x4A,
    InfoEnum.DEVICESERIAL: 0x4B,
    InfoEnum.HARDVERSION: 0x4C,
    InfoEnum.MODEL_ID: 0x48,
}


# How long a printer may still be printing when a label has been sent. 80 rows a
# second is 10 mm/s at 203 dpi, slower than these printers feed.
_END_PRINT_SECONDS = 15.0
_SLOWEST_ROWS_PER_SECOND = 80.0


def _expected_response_codes(request_code: int, data: bytes) -> frozenset[int]:
    if request_code == RequestCodeEnum.GET_INFO:
        if len(data) != 1:
            raise ValueError("GET_INFO requires one supported subtype byte")
        try:
            return frozenset({_INFO_RESPONSE_CODES[data[0]]})
        except KeyError as exc:
            raise ValueError(f"Unsupported GET_INFO subtype 0x{data[0]:02x}") from exc

    try:
        return _STATIC_RESPONSE_CODES[request_code]
    except KeyError as exc:
        raise ValueError(
            f"No Niimbot response mapping for request 0x{request_code:02x}"
        ) from exc


def _is_device_error(packet: "NiimbotPacket | None") -> bool:
    return packet is not None and packet.type in {0x00, 0xDB}


# The codes of niimbluelib's PrinterErrorCode that a person can do something about.
_FAULTS = {
    1: PrinterStatusCode.COVER_OPEN,
    2: PrinterStatusCode.PAPER_OUT,
    3: PrinterStatusCode.LOW_BATTERY,
    7: PrinterStatusCode.OVERHEATED,
    8: PrinterStatusCode.PAPER_OUT,
    9: PrinterStatusCode.BUSY,
    13: PrinterStatusCode.RIBBON,
    14: PrinterStatusCode.RIBBON,
    15: PrinterStatusCode.RIBBON,
}


class NiimbotPrintError(RuntimeError):
    def __init__(
        self,
        stage: str,
        delivery_uncertain: bool,
        message: str | None = None,
    ) -> None:
        self.stage = stage
        self.delivery_uncertain = delivery_uncertain
        super().__init__(message or f"Niimbot print failed during {stage}.")


class NiimbotPacket:
    def __init__(self, type_: int, data: bytes) -> None:
        self.type = int(type_)
        self.data = bytes(data)

    @classmethod
    def from_bytes(cls, pkt: bytes) -> "NiimbotPacket | None":
        if len(pkt) < 7 or pkt[:2] != b"\x55\x55" or pkt[-2:] != b"\xaa\xaa":
            return None
        type_ = pkt[2]
        length = pkt[3]
        if len(pkt) != length + 7:
            return None
        data = pkt[4 : 4 + length]

        checksum = type_ ^ length
        for value in data:
            checksum ^= value

        if checksum != pkt[-3]:
            logger.warning(
                f"Packet checksum mismatch! Expected {pkt[-3]}, got {checksum}"
            )
            return None
        return cls(type_, data)

    def to_bytes(self) -> bytes:
        return frame(self.type, self.data)


@dataclass
class _PageIndexWaiter:
    event: asyncio.Event
    loop: asyncio.AbstractEventLoop
    generation: int
    receive_offset: int


class NiimbotClient(BasePrinterClient):
    def __init__(self, device, hardware_info, printer_profile, settings) -> None:
        super().__init__(device, hardware_info, printer_profile, settings)
        self.client: BleakClient | None = None
        self.notify_uuid: str | None = None
        self.write_uuid: str | None = None
        self._write_with_response = False
        self._selected: BleakGATTCharacteristic | None = None
        self._buffer = bytearray()
        self._received_byte_count = 0
        self._events: dict[int, tuple[asyncio.Event, asyncio.AbstractEventLoop]] = {}
        self._expected_responses: dict[int, frozenset[int]] = {}
        self._responses: dict[int, NiimbotPacket] = {}
        self._command_lock = asyncio.Lock()
        self._print_state_lock = threading.Lock()
        self._print_active = False
        self._print_device_error: NiimbotPacket | None = None
        self._stage = "connect"
        self._data_sent = False  # Later failures may leave a printed label.
        self._completion_waiter: _PageIndexWaiter | None = None
        self._completion_generation = 0
        self._completion_timeout = 5.0
        self._completion_poll_interval = 0.3
        self._completion_query_timeout = 1.0
        self._connect_result: int | None = None
        self._protocol_version: int | None = None
        self._model_id: int | None = None
        self._resolved_protocol_variant: str | None = None
        self._ble_profile = get_ble_transport_profile("niimbot")

    def _clear_protocol_state(self) -> None:
        self._clear_completion_state()
        self._connect_result = None
        self._protocol_version = None
        self._model_id = None
        self._resolved_protocol_variant = None

    def _clear_completion_state(self) -> None:
        self._completion_generation += 1
        self._completion_waiter = None

    def _arm_page_index_waiter(self) -> _PageIndexWaiter:
        self._completion_generation += 1
        waiter = _PageIndexWaiter(
            asyncio.Event(),
            asyncio.get_running_loop(),
            self._completion_generation,
            self._received_byte_count,
        )
        self._completion_waiter = waiter
        return waiter

    def _disarm_page_index_waiter(self, waiter: _PageIndexWaiter) -> None:
        if self._completion_waiter is waiter:
            self._completion_generation += 1
            self._completion_waiter = None

    def _publish_page_index(
        self,
        waiter: _PageIndexWaiter,
        generation: int,
        packet: NiimbotPacket,
    ) -> None:
        if (
            self._completion_waiter is not waiter
            or self._completion_generation != generation
            or waiter.generation != generation
        ):
            return
        if _is_device_error(packet):
            waiter.event.set()
            return
        if (
            packet.type == 0xE0
            and len(packet.data) >= 2
            and int.from_bytes(packet.data[:2], byteorder="big") == 1
        ):
            waiter.event.set()

    def _begin_print(self) -> None:
        with self._print_state_lock:
            self._print_device_error = None
            self._print_active = True

    def _finish_print(self) -> None:
        with self._print_state_lock:
            self._print_active = False
            self._print_device_error = None

    def _fault(self, packet: NiimbotPacket, stage: str) -> Exception:
        """Turn an error packet into what went wrong, in words for the user."""
        if packet.type == 0x00:
            return NiimbotPrintError(
                stage,
                self._data_sent,
                f"The printer does not support a command of {stage}.",
            )
        code = packet.data[0] if packet.data else 0
        fault = PrinterNotReadyError(
            f"Niimbot error 0x{code:02x} during {stage}",
            _FAULTS.get(code, PrinterStatusCode.PRINTER_ERROR),
        )
        mark_delivery(fault, uncertain=self._data_sent)
        return fault

    def _raise_for_print_device_error(self, stage: str) -> None:
        with self._print_state_lock:
            packet = self._print_device_error if self._print_active else None
        if packet is not None:
            raise self._fault(packet, stage)

    def _publish_response(
        self,
        req_code: int,
        packet: NiimbotPacket,
        expected_event: asyncio.Event,
    ) -> None:
        event_data = self._events.get(req_code)
        if event_data is None or event_data[0] is not expected_event:
            return
        current_response = self._responses.get(req_code)
        if current_response is not None and _is_device_error(current_response):
            return
        self._responses[req_code] = packet
        expected_event.set()

    def _on_notify(self, sender, payload: bytearray) -> None:
        """Route raw Bleak notification packets back onto the waiting asyncio loop safely."""
        self._buffer.extend(payload)
        self._received_byte_count += len(payload)

        while True:
            start = self._buffer.find(b"\x55\x55")
            if start == -1:
                if self._buffer.endswith(b"\x55"):
                    self._buffer[:] = b"\x55"
                else:
                    self._buffer.clear()
                return
            if start > 0:
                del self._buffer[:start]

            if len(self._buffer) < 7:
                return

            length = self._buffer[3]
            total_length = length + 7
            if len(self._buffer) < total_length:
                return

            if self._buffer[total_length - 2 : total_length] != b"\xaa\xaa":
                del self._buffer[:2]
                continue

            # Exclude a frame that began before its page waiter was armed.
            packet_start_offset = self._received_byte_count - len(self._buffer)
            packet_bytes = bytes(self._buffer[:total_length])
            del self._buffer[:total_length]

            packet = NiimbotPacket.from_bytes(packet_bytes)
            if packet is None:
                continue

            # A refusal belongs to the command that waits for a reply, if one does.
            if packet.type == 0xDB or (packet.type == 0x00 and not self._events):
                with self._print_state_lock:
                    if self._print_active and self._print_device_error is None:
                        self._print_device_error = packet

            if _is_device_error(packet) or packet.type == 0xE0:
                waiter = self._completion_waiter
                is_new_page_event = (
                    packet.type == 0xE0
                    and waiter is not None
                    and packet_start_offset >= waiter.receive_offset
                )
                if (
                    waiter is not None
                    and not waiter.loop.is_closed()
                    and (_is_device_error(packet) or is_new_page_event)
                ):
                    waiter.loop.call_soon_threadsafe(
                        self._publish_page_index,
                        waiter,
                        waiter.generation,
                        packet,
                    )

            matched_req_code = next(
                (
                    req_code
                    for req_code, response_codes in self._expected_responses.items()
                    if packet.type in response_codes
                ),
                None,
            )
            if _is_device_error(packet) and self._events:
                matched_req_code = next(iter(self._events))

            if matched_req_code is None:
                logger.debug(
                    f"Unsolicited packet received: type={packet.type}, data={packet.data.hex()}"
                )
                continue

            event_data = self._events.get(matched_req_code)
            if event_data is None:
                continue

            event, loop = event_data
            if loop.is_closed():
                continue

            loop.call_soon_threadsafe(
                self._publish_response,
                matched_req_code,
                packet,
                event,
            )

    async def connect(self) -> bool:
        self._clear_protocol_state()
        self._buffer.clear()
        self._received_byte_count = 0
        self._events.clear()
        self._expected_responses.clear()
        self._responses.clear()
        self._write_with_response = False

        address = self.connection_attempts(DeviceTransport.BLE)[0].address

        logger.info(f"Attempting native BLE connection to {address}...")

        async for attempt in self.connection_tries():
            try:
                self.client = BleakClient(address)
                await self.client.connect(timeout=10.0)

                self.notify_uuid = None
                self.write_uuid = None
                self._write_with_response = False

                PREFERRED_COMBINED = ["bef8d6c9-9c21-4c9e-b632-bd58c1009f9f"]
                PREFERRED_WRITE = ["49535343-8841-43f4-a8d4-ecbe34729bb3"]
                PREFERRED_NOTIFY = ["49535343-1e4d-4bd9-ba61-23c647249616"]

                preferred_service_uuid = (
                    self._ble_profile.preferred_service_uuid.lower()
                )
                for service in self.client.services:
                    if str(service.uuid).lower() != preferred_service_uuid:
                        continue
                    for char in service.characteristics:
                        props = {str(value).lower() for value in char.properties}
                        if self.write_uuid is None and (
                            "write" in props or "write-without-response" in props
                        ):
                            self.write_uuid = char.uuid
                        if self.notify_uuid is None and (
                            "notify" in props or "indicate" in props
                        ):
                            self.notify_uuid = char.uuid

                for service in self.client.services:
                    for char in service.characteristics:
                        uuid_str = str(char.uuid).lower()
                        if uuid_str in PREFERRED_COMBINED and not (
                            self.write_uuid and self.notify_uuid
                        ):
                            self.write_uuid = char.uuid
                            self.notify_uuid = char.uuid
                        elif uuid_str in PREFERRED_WRITE and self.write_uuid is None:
                            self.write_uuid = char.uuid
                        elif uuid_str in PREFERRED_NOTIFY and self.notify_uuid is None:
                            self.notify_uuid = char.uuid

                if not self.write_uuid or not self.notify_uuid:
                    for service in self.client.services:
                        for char in service.characteristics:
                            uuid_str = str(char.uuid).lower()
                            props = char.properties

                            # Skip the Air Patch which breaks normal communication
                            if "aca3-481c-91ec-d85e28a60318" in uuid_str:
                                continue

                            if not self.write_uuid and (
                                "write" in props or "write-without-response" in props
                            ):
                                self.write_uuid = char.uuid
                            if not self.notify_uuid and (
                                "notify" in props or "indicate" in props
                            ):
                                self.notify_uuid = char.uuid

                if not self.write_uuid or not self.notify_uuid:
                    raise RuntimeError(
                        "Could not find valid TX/RX characteristics for Niimbot."
                    )
                self._selected = self._write_characteristic()
                self._write_with_response = self._selected_write_requires_response()

                logger.debug(
                    f"Bound to RX (notify): {self.notify_uuid} | TX (write): {self.write_uuid}"
                )
                await self.client.start_notify(self.notify_uuid, self._on_notify)

                logger.info("Executing initial hardware handshake...")
                await self.send_command(RequestCodeEnum.HEARTBEAT, b"\x01", timeout=1.0)
                await self.send_command(
                    RequestCodeEnum.GET_INFO,
                    bytes([InfoEnum.DEVICESERIAL.value]),
                    timeout=1.0,
                )

                logger.info("Connected successfully.")
                return True
            except Exception as exc:
                logger.warning(f"Connection attempt {attempt} failed: {exc}")
                self.last_error = exc
                if self.client and self.client.is_connected:
                    with suppress(BaseException):
                        await self.client.disconnect()
                self.client = None
                self.notify_uuid = None
                self.write_uuid = None
                self._write_with_response = False

        logger.error("All connection attempts failed.")
        return False

    async def disconnect(self) -> None:
        try:
            logger.info("Disconnecting...")
            if self.client and self.client.is_connected:
                if self.notify_uuid is not None:
                    with suppress(BaseException):
                        await self.client.stop_notify(self.notify_uuid)
                await self.client.disconnect()
        finally:
            self.client = None
            self.notify_uuid = None
            self.write_uuid = None
            self._write_with_response = False
            self._buffer.clear()
            self._received_byte_count = 0
            self._events.clear()
            self._expected_responses.clear()
            self._responses.clear()
            self._finish_print()
            self._clear_protocol_state()

    async def send_command(
        self,
        req_code: int,
        data: bytes = b"",
        timeout: float = 5.0,
    ) -> NiimbotPacket | None:
        request_code = int(req_code)
        payload = bytes(data)
        response_codes = _expected_response_codes(request_code, payload)
        packet = NiimbotPacket(request_code, payload)

        async with self._command_lock:
            loop = asyncio.get_running_loop()
            event = asyncio.Event()
            self._responses.pop(request_code, None)
            self._events[request_code] = (event, loop)
            self._expected_responses[request_code] = response_codes

            logger.debug(f"Sending cmd {request_code} (payload: {payload.hex()})")
            try:
                await self.write_raw(packet.to_bytes())
                try:
                    await asyncio.wait_for(event.wait(), timeout)
                except TimeoutError:
                    logger.warning(f"Cmd {request_code} TIMED OUT after {timeout}s.")
                    return None

                response = self._responses.pop(request_code, None)
                logger.debug(
                    f"Cmd {request_code} ACK'd. Response: "
                    f"{response.data.hex() if response else 'None'}"
                )
                return response
            finally:
                current = self._events.get(request_code)
                if current is not None and current[0] is event:
                    self._events.pop(request_code, None)
                    self._expected_responses.pop(request_code, None)

    def _write_characteristic(self) -> BleakGATTCharacteristic | None:
        if self.client is None or self.write_uuid is None:
            return None
        selected_uuid = str(self.write_uuid).lower()
        for service in self.client.services:
            for characteristic in service.characteristics:
                if str(characteristic.uuid).lower() == selected_uuid:
                    return characteristic
        return None

    def _selected_write_requires_response(self) -> bool:
        characteristic = self._write_characteristic()
        if characteristic is None:
            return False
        properties = {str(name).lower() for name in characteristic.properties}
        return "write" in properties and "write-without-response" not in properties

    async def write_raw(self, data: bytes) -> None:
        """Send one frame, in one write if the connection takes it."""
        client = self.client
        write_uuid = self.write_uuid
        if not client or not client.is_connected or not write_uuid:
            raise RuntimeError("BLE client disconnected during write.")

        chunk_size = max(self._ble_profile.standard_chunk_cap, self._largest_write())
        delay_seconds = self._ble_profile.standard_write_delay_ms / 1000.0
        for i in range(0, len(data), chunk_size):
            chunk = data[i : i + chunk_size]
            self._raise_for_print_device_error(self._stage)
            await client.write_gatt_char(
                write_uuid,
                chunk,
                response=self._write_with_response,
            )
            self._raise_for_print_device_error(self._stage)
            if delay_seconds:
                await asyncio.sleep(delay_seconds)

    def _largest_write(self) -> int:
        # Asked each time, because some systems learn it only after connecting.
        size = getattr(self._selected, "max_write_without_response_size", 0)
        return size if isinstance(size, int) else 0

    def _layout(self) -> PaperImageLayout:
        # The firmware centres a narrower label by the tape that it reads over RFID.
        return PaperImageLayout(
            render_width_px=int(self.hardware_info.get("width_px") or 96),
            label_width_px=self.hardware_info.get("label_width_px"),
            fill_width=False,
            is_precut=True,
        )

    def _prepare_print_image(self, image: Image.Image) -> Image.Image:
        (fitted,) = prepare_paper_images([image], self._layout())
        padded_width = _whole_bytes(fitted.width)
        if padded_width == fitted.width:
            return fitted
        with closing(fitted):
            padded = Image.new("RGB", (padded_width, fitted.height), "white")
            padded.paste(fitted, (0, 0))
            return padded

    def validate_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
    ) -> int:
        planned_labels = super().validate_images(images, split_mode)
        layout = self._layout()
        pixels = 0
        for width, height in plan_image_layout(images, layout, split_mode=split_mode):
            pixels = validate_image_budget(_whole_bytes(width), height, pixels)
        return planned_labels

    def _require_positive_ack(
        self,
        request_code: int,
        request_data: bytes,
        packet: NiimbotPacket | None,
        stage: str,
    ) -> None:
        if packet is None:
            message = f"Printer did not acknowledge {stage}."
        elif _is_device_error(packet):
            raise self._fault(packet, stage)
        elif packet.type not in _expected_response_codes(request_code, request_data):
            message = (
                f"Printer returned response 0x{packet.type:02x} instead of "
                f"an expected response for {stage}."
            )
        elif packet.data != b"\x01":
            message = (
                f"Printer returned an invalid {stage} response: {packet.data.hex()}."
            )
        else:
            return
        raise NiimbotPrintError(stage, self._data_sent, message)

    async def _command(
        self, stage: str, request_code: RequestCodeEnum, data: bytes, timeout: float
    ) -> NiimbotPacket | None:
        """Send a command of a print, and stop if the printer reports a fault."""
        self._stage = stage
        self._raise_for_print_device_error(stage)
        packet = await self.send_command(request_code, data, timeout=timeout)
        self._raise_for_print_device_error(stage)
        return packet

    async def _require(
        self,
        stage: str,
        request_code: RequestCodeEnum,
        data: bytes = b"\x01",
        timeout: float = 2.0,
    ) -> None:
        packet = await self._command(stage, request_code, data, timeout)
        self._require_positive_ack(request_code, data, packet, stage)

    async def _reset(self, stage: str, request_code: RequestCodeEnum) -> None:
        """Close what an earlier print left open. No reply or a refusal is fine."""
        packet = await self._command(stage, request_code, b"\x01", 1.0)
        if packet is not None and packet.type == 0xDB:
            raise self._fault(packet, stage)

    def _printing_seconds(self, rows: int) -> float:
        return rows / _SLOWEST_ROWS_PER_SECOND

    async def _finish_when_ready(
        self,
        request_code: RequestCodeEnum,
        stage: str,
        *,
        reply_timeout: float,
        busy_timeout: float,
    ) -> None:
        """Repeat a closing command while the printer answers 00, still printing."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + busy_timeout
        while True:
            packet = await self._command(stage, request_code, b"\x01", reply_timeout)
            if (
                packet is None
                or packet.type not in _expected_response_codes(request_code, b"\x01")
                or packet.data != b"\x00"
            ):
                break
            await asyncio.sleep(self._completion_poll_interval)
            remaining = deadline - loop.time()
            if remaining <= 0:
                raise NiimbotPrintError(
                    stage,
                    self._data_sent,
                    f"Printer was still busy {busy_timeout:.0f} seconds after the "
                    "label was sent.",
                )
            reply_timeout = min(reply_timeout, remaining)
        self._require_positive_ack(request_code, b"\x01", packet, stage)

    async def _wait_for_end_page_ack(self, timeout: float = 15.0) -> None:
        await self._finish_when_ready(
            RequestCodeEnum.END_PAGE_PRINT,
            "end_page",
            reply_timeout=timeout,
            busy_timeout=timeout,
        )

    async def _wait_for_end_print_ack(self, rows: int) -> None:
        await self._finish_when_ready(
            RequestCodeEnum.END_PRINT,
            "end_print",
            reply_timeout=3.0,
            busy_timeout=_END_PRINT_SECONDS + self._printing_seconds(rows),
        )

    async def _ask(
        self, request_code: RequestCodeEnum, data: bytes, reply_code: int
    ) -> bytes | None:
        """Ask for a fact that older firmware may not know."""
        packet = await self.send_command(request_code, data, timeout=1.0)
        if packet is None:
            return None
        if packet.type == 0xDB and packet.data and packet.data[0] in _FAULTS:
            raise self._fault(packet, self._stage)
        return packet.data if packet.type == reply_code else None

    async def _choose_recipe(self) -> PrintRecipe:
        """Let the printer say which model and protocol it has.

        Its Bluetooth name decides when it does not answer.
        """
        self._stage = "protocol_probe"
        variant = str(self.hardware_info.get("protocol_variant") or "b21_v1")
        if variant not in VARIANTS:
            raise NiimbotPrintError(
                self._stage,
                False,
                f"Unsupported NIIMBOT protocol variant: {variant!r}.",
            )
        self._protocol_version = None
        reply = await self._ask(RequestCodeEnum.CONNECT, b"\x01", 0xC2)
        self._connect_result = None if reply is None else connect_result(reply)
        if self._connect_result == 3:
            status = await self._ask(RequestCodeEnum.GET_STATUS_DATA, b"\x01", 0xB5)
            # As upstream: a printer that connects this way has at least version 2.
            self._protocol_version = protocol_version(status or b"") or 2
        elif self._connect_result is not None:
            self._protocol_version = self._connect_result - 1

        reply = await self._ask(
            RequestCodeEnum.GET_INFO, bytes((InfoEnum.MODEL_ID.value,)), 0x48
        )
        self._model_id = None if reply is None else model_id(reply)
        known = None if self._model_id is None else KNOWN_MODELS.get(self._model_id)
        is_chosen = self.hardware_info.get("detection_status") == "chosen"
        own_recipes = MODEL_NAMES.get(str(self.hardware_info.get("model_id")), {})
        if known is not None:
            dpi = int(self.hardware_info.get("dpi") or 203)
            if known.dpi != dpi:
                raise NiimbotPrintError(
                    self._stage,
                    False,
                    f"This printer is a {known.name} and prints {known.dpi} dots per "
                    f"inch, but the {'chosen model' if is_chosen else 'model with its Bluetooth name'} has {dpi}.",
                )
            # A model chosen by hand overrides the table, in case that is wrong.
            if not is_chosen or known.variant in own_recipes.values():
                variant = known.variant
        elif self._connect_result is None:
            logger.warning("The printer did not say what it is; using %s.", variant)
        self._resolved_protocol_variant = recipe_name(variant, self._protocol_version)
        logger.debug(
            "NIIMBOT probe: connect_result=%s protocol_version=%s model_id=%s variant=%s",
            self._connect_result,
            self._protocol_version,
            self._model_id,
            self._resolved_protocol_variant,
        )
        return RECIPES[self._resolved_protocol_variant]

    async def _wait_for_page_event(self, waiter: _PageIndexWaiter, rows: int) -> None:
        self._stage = "completion"
        timeout = self._completion_timeout + self._printing_seconds(rows)
        try:
            await asyncio.wait_for(waiter.event.wait(), timeout=timeout)
        except TimeoutError as exc:
            raise NiimbotPrintError(
                self._stage, True, "Printer did not report that the label is done."
            ) from exc
        self._raise_for_print_device_error(self._stage)

    async def _wait_for_page_status(self, rows: int) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._completion_timeout + self._printing_seconds(rows)
        while (remaining := deadline - loop.time()) > 0:
            packet = await self._command(
                "completion",
                RequestCodeEnum.GET_PRINT_STATUS,
                b"\x01",
                min(self._completion_query_timeout, remaining),
            )
            if packet is not None and packet.type == 0xB3:
                # Only the longest form of the reply has an error code.
                if len(packet.data) == 10 and packet.data[6]:
                    raise self._fault(
                        NiimbotPacket(0xDB, packet.data[6:7]), self._stage
                    )
                if int.from_bytes(packet.data[:2], byteorder="big") >= 1:
                    return
            await asyncio.sleep(self._completion_poll_interval)
        raise NiimbotPrintError(
            "completion", True, "Printer did not report that the label is done."
        )

    def _encode_label(
        self, image: Image.Image, recipe: PrintRecipe, dither: bool
    ) -> tuple[bytes, int, tuple[bytes, ...]]:
        with closing(self._prepare_print_image(image)) as prepared:
            raster = image_to_raster(prepared, PixelFormat.BW1, dither=dither)
        head_width = self._layout().render_width_px
        rows = encode_d_rows(
            raster, count_width=0 if recipe.counts_whole_rows else head_width
        )
        return recipe.page_size(raster.height, raster.width), raster.height, rows

    async def _print_label(
        self,
        image: Image.Image,
        recipe: PrintRecipe,
        density: int,
        label_type: int,
        dither: bool,
    ) -> None:
        self._stage = "raster_prepare"
        page_size, height, rows = await run_in_thread(
            lambda: self._encode_label(image, recipe, dither)
        )

        # A print left open makes some firmware refuse the next one as too full.
        await self._reset("reset_end_print", RequestCodeEnum.END_PRINT)
        if recipe.clears_page:
            await self._reset("reset_clear", RequestCodeEnum.ALLOW_PRINT_CLEAR)

        await self._require(
            "set_label_density",
            RequestCodeEnum.SET_LABEL_DENSITY,
            bytes((density,)),
            1.0,
        )
        await self._require(
            "set_label_type", RequestCodeEnum.SET_LABEL_TYPE, bytes((label_type,)), 1.0
        )
        await self._require("start_print", RequestCodeEnum.START_PRINT, recipe.start)
        if recipe.clears_page:
            await self._require("page_clear", RequestCodeEnum.ALLOW_PRINT_CLEAR)
        if recipe.starts_page:
            await self._require("start_page_print", RequestCodeEnum.START_PAGE_PRINT)
        else:
            # The B21 Pro loses the first packet after the start, so send a spare one.
            await self.write_raw(
                NiimbotPacket(RequestCodeEnum.GET_PRINT_STATUS, b"\x01").to_bytes()
            )
        await self._require("set_dimension", RequestCodeEnum.SET_DIMENSION, page_size)
        if recipe.sets_quantity:
            await self._require(
                "set_quantity", RequestCodeEnum.SET_QUANTITY, b"\x00\x01"
            )

        # Armed before the label, because a short one can be done before it is asked.
        waiter = self._arm_page_index_waiter()
        try:
            self._stage = "raster_write"
            logger.debug("Streaming %s row frame(s)...", len(rows))
            for row in rows:
                self._raise_for_print_device_error(self._stage)
                self._data_sent = True
                await self.write_raw(row)
            await self._wait_for_end_page_ack()
            if recipe.finish is Finish.PAGE_EVENT:
                await self._wait_for_page_event(waiter, height)
            elif recipe.finish is Finish.STATUS:
                await self._wait_for_page_status(height)
            await self._wait_for_end_print_ack(height)
        finally:
            self._disarm_page_index_waiter(waiter)

    def _density(self) -> int:
        default = int(self.hardware_info.get("default_energy", 3) or 3)
        highest = max(1, int(self.hardware_info.get("max_density", 5) or 5))
        chosen = self.printer_profile.energy if self.printer_profile else None
        return max(1, min(int(chosen or default), highest))

    async def print_images(
        self,
        images: list[Image.Image],
        split_mode: bool = False,
        dither: bool = True,
    ) -> None:
        self.validate_images(images, split_mode)
        is_continuous = self.hardware_info.get("media_type") == "continuous"
        label_type = 2 if is_continuous else 1
        self._data_sent = False
        finished = False
        try:
            recipe = await self._choose_recipe()
            # Only now: a question that the printer does not know must not stop a job.
            self._begin_print()
            for number, image in enumerate(images, start=1):
                logger.info("Printing label %s of %s", number, len(images))
                await self._print_label(
                    image, recipe, self._density(), label_type, dither
                )
            finished = True
        except (NiimbotPrintError, PrinterNotReadyError) as exc:
            logger.error(f"Print job FAILED: {exc}")
            raise
        except Exception as exc:
            logger.error(f"Print job FAILED: {exc}")
            raise NiimbotPrintError(
                self._stage,
                self._data_sent,
                f"Print failed during {self._stage}: {exc}",
            ) from exc
        finally:
            self._clear_completion_state()
            # First forget the fault, or it would stop the command that ends the job.
            self._finish_print()
            if not finished:
                await self._end_failed_print()

    async def _end_failed_print(self) -> None:
        try:
            await self.send_command(RequestCodeEnum.END_PRINT, b"\x01", timeout=1.0)
        except Exception as exc:
            logger.debug(f"The printer could not be told to end the print: {exc}")
