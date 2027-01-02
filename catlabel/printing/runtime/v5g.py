from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from ...protocol.families.v5g import (
    V5G_CONNECT_QUERY_PACKET,
    V5G_FAULT_REASONS,
    V5G_TEMPERATURE_QUERY_PACKET,
    decode_density_payload,
    encode_density_payload,
)
from ...protocol.family import ProtocolFamily
from ...protocol.packet import (
    PrefixedPacketStreamDecoder,
    make_packet,
    prefixed_packet_opcode,
    prefixed_packet_payload,
    split_prefixed_packets,
)
from ..errors import PrinterNotReadyError, naming_faults
from .base import RuntimeController


@dataclass(frozen=True)
class DensityLevels:
    low: int
    middle: int
    high: int


@dataclass(frozen=True)
class V5GContinuousPlan:
    begin_density_value: int
    unchanged_packet_count: int
    minimum_density_value: int
    update_first_packet: bool
    clamp_low_70: bool = False


@dataclass
class _V5GSessionState:
    temperature_c: int = -1
    d2_status: bool = False
    didian_status: bool = False
    printing: bool = False
    helper_kind: str | None = None
    density_profile_key: str | None = None
    last_complete_time: float = 0.0
    last_density_value: int | None = None
    last_single_density_value: int = 0
    last_print_record_copies: int = 0
    last_print_record_density: int | None = None
    last_print_mode_is_text: bool = False
    pending_reset_task: asyncio.Task | None = None
    fault: int | None = None
    job_fault: int | None = None


def supports_v5g_d2_status(density_profile_key: str | None) -> bool:
    return density_profile_key in {"mx06", "mx08", "mx09"}


def supports_v5g_didian_status(density_profile_key: str | None) -> bool:
    return density_profile_key in {"mx09"}


def clamp_density_value(value: int) -> int:
    return max(0, min(0xFFFF, int(value)))


def mx06_single_density_value(current_value: int, last_density_value: int) -> int:
    # MX06-style single jobs clamp hard to avoid immediate thermal spikes after
    # a recent dense print.
    value = current_value
    if last_density_value > 0:
        value = min(last_density_value, current_value)
    if value > 150:
        value = 150
    value -= 20
    if value < 70:
        value = 70
    return clamp_density_value(value)


def mx10_single_density_value(
    temperature_c: int, levels: DensityLevels, current_value: int
) -> int:
    # These temperature breakpoints mirror the step-down helper used by MX10-
    # style devices once the head moves out of the safe range.
    value = current_value
    if temperature_c < 55:
        if value >= levels.middle:
            value = levels.middle - 20
    elif temperature_c < 60:
        if value >= levels.low:
            value = levels.low - 10
    elif temperature_c < 65:
        if value >= levels.low:
            value = levels.low - 30
    elif temperature_c < 70:
        if value >= levels.low:
            value = levels.low - 55
    elif temperature_c < 75:
        value = 80
    return clamp_density_value(value)


def pd01_single_density_value(
    temperature_c: int, levels: DensityLevels, current_value: int
) -> int:
    # PD01 follows a slightly shallower fallback curve than MX10 at the same
    # temperatures.
    value = current_value
    if temperature_c < 55:
        if value >= levels.middle:
            value = levels.middle - 10
    elif temperature_c < 60:
        if value >= levels.middle:
            value = levels.middle - 20
    elif temperature_c < 70:
        if value >= levels.low:
            value = levels.low
    else:
        value = 90 if temperature_c < 75 else 80
    return clamp_density_value(value)


def mx10_continuous_plan(
    temperature_c: int, levels: DensityLevels, current_value: int
) -> V5GContinuousPlan:
    # Continuous jobs keep the first few density packets steady, then decay
    # toward a floor that depends on the current head temperature.
    begin_value = min(levels.middle, current_value)
    unchanged_packets = 4
    minimum_value = 95
    update_first = False
    if temperature_c <= 50:
        if begin_value >= levels.middle - 20:
            begin_value = levels.middle - 20
            unchanged_packets = 1
            minimum_value = 90
            update_first = True
    elif temperature_c <= 55:
        if begin_value >= levels.low - 5:
            begin_value = levels.low - 5
            unchanged_packets = 1
            minimum_value = 85
            update_first = True
    elif temperature_c <= 60:
        if begin_value >= levels.low - 20:
            begin_value = levels.low - 20
            unchanged_packets = 1
            minimum_value = 75
            update_first = True
    elif temperature_c <= 65:
        if begin_value >= levels.low - 50:
            begin_value = levels.low - 50
            unchanged_packets = 1
            minimum_value = 70
            update_first = True
    else:
        begin_value = 80
        unchanged_packets = 1
        minimum_value = 70
        update_first = True
    return V5GContinuousPlan(
        begin_density_value=clamp_density_value(begin_value),
        unchanged_packet_count=max(0, unchanged_packets),
        minimum_density_value=clamp_density_value(minimum_value),
        update_first_packet=update_first,
    )


def pd01_continuous_plan(
    temperature_c: int,
    levels: DensityLevels,
    current_value: int,
    *,
    shallow: bool = False,
) -> V5GContinuousPlan:
    # PD01 has two related curves; the shallow branch is kept here for parity
    # with the observed firmware helper even though normal jobs use the default
    # branch today.
    begin_value = min(levels.middle, current_value)
    unchanged_packets = 4
    minimum_value = 95
    update_first = False
    if shallow:
        if temperature_c <= 50:
            if begin_value >= levels.middle:
                begin_value = levels.middle
                unchanged_packets = 1
                minimum_value = 90
                update_first = True
        elif temperature_c <= 55:
            if begin_value >= levels.middle - 10:
                begin_value = levels.middle - 10
                unchanged_packets = 1
                minimum_value = 85
                update_first = True
        elif temperature_c <= 60:
            if begin_value >= levels.low:
                begin_value = levels.low
                unchanged_packets = 1
                minimum_value = 75
                update_first = True
        elif temperature_c <= 65:
            if begin_value >= levels.low:
                begin_value = levels.low
                unchanged_packets = 1
                minimum_value = 70
                update_first = True
        else:
            begin_value = 90
            unchanged_packets = 1
            minimum_value = 70
            update_first = True
    else:
        if temperature_c <= 50:
            if begin_value >= levels.middle - 10:
                begin_value = levels.middle - 10
                unchanged_packets = 1
                minimum_value = 90
                update_first = True
        elif temperature_c <= 55:
            if begin_value >= levels.low - 5:
                begin_value = levels.low - 5
                unchanged_packets = 1
                minimum_value = 85
                update_first = True
        elif temperature_c <= 60:
            if begin_value >= levels.low - 20:
                begin_value = levels.low - 20
                unchanged_packets = 1
                minimum_value = 75
                update_first = True
        elif temperature_c <= 65:
            if begin_value >= levels.low - 50:
                begin_value = levels.low - 50
                unchanged_packets = 1
                minimum_value = 70
                update_first = True
        else:
            begin_value = 80
            unchanged_packets = 1
            minimum_value = 70
            update_first = True
    return V5GContinuousPlan(
        begin_density_value=clamp_density_value(begin_value),
        unchanged_packet_count=max(0, unchanged_packets),
        minimum_density_value=clamp_density_value(minimum_value),
        update_first_packet=update_first,
    )


def mx06_continuous_plan(
    levels: DensityLevels,
    current_value: int,
    *,
    last_record_density: int | None,
    recent_completion: bool,
) -> V5GContinuousPlan:
    # MX06 reuses the last completed density as a restart hint; recent jobs use
    # a harder clamp to avoid overheating on back-to-back prints.
    begin_value = min(levels.middle, current_value)
    if last_record_density is not None:
        if recent_completion:
            begin_value = min(last_record_density, begin_value) - 10
            clamp_low_70 = True
        else:
            begin_value = min(110, begin_value)
            clamp_low_70 = False
    else:
        begin_value = min(110, begin_value)
        clamp_low_70 = False
    return V5GContinuousPlan(
        begin_density_value=clamp_density_value(begin_value),
        unchanged_packet_count=4,
        minimum_density_value=95,
        update_first_packet=True,
        clamp_low_70=clamp_low_70,
    )


def mx10_continuous_series(
    start_value: int, count: int, *, minimum_value: int
) -> list[int]:
    values: list[int] = []
    step = 15 if start_value > 135 else 10
    for index in range(1, max(0, count) + 1):
        current = start_value - (step * index)
        if current < minimum_value:
            current = minimum_value
        values.append(clamp_density_value(current))
    return values


def v5g_continuous_series(
    start_value: int, count: int, *, clamp_low_70: bool = False
) -> list[int]:
    values: list[int] = []
    step = 5 if clamp_low_70 else 10
    for index in range(1, max(0, count) + 1):
        current = start_value - (step * index)
        if clamp_low_70 and current < 70:
            current = 70
        values.append(clamp_density_value(current))
    return values


def pd01_continuous_series(
    start_value: int, count: int, *, shallow: bool = False
) -> list[int]:
    values: list[int] = []
    current = start_value
    for _ in range(max(0, count)):
        if shallow:
            current -= 5
            if current < 95:
                current = 95
        else:
            if current > 90:
                step = 15
            elif current == 90:
                step = 10
            else:
                step = 5
            current -= step
            if current < 55:
                current = 55
        values.append(clamp_density_value(current))
    return values


class V5GRuntimeController(RuntimeController):
    def __init__(
        self,
        *,
        helper_kind: str | None = None,
        density_profile_key: str | None = None,
        density_profile: Any | None = None,
        density_levels: Mapping[str, object] | None = None,
    ) -> None:
        self._state = _V5GSessionState(
            helper_kind=helper_kind,
            density_profile_key=density_profile_key,
        )
        self._density_profile = density_profile
        self._density_levels = density_levels
        self._decoder = PrefixedPacketStreamDecoder(ProtocolFamily.V5G)

    def adopt_previous(self, previous: RuntimeController | None) -> None:
        if not isinstance(previous, V5GRuntimeController):
            return
        helper_kind = self._state.helper_kind
        density_profile_key = self._state.density_profile_key
        pending_reset_task = self._state.pending_reset_task
        density_profile = self._density_profile
        density_levels = self._density_levels
        self._decoder = previous._decoder
        self._state = previous._state
        self._state.helper_kind = helper_kind or self._state.helper_kind
        self._state.density_profile_key = (
            density_profile_key or self._state.density_profile_key
        )
        self._state.pending_reset_task = pending_reset_task
        self._density_profile = density_profile or previous._density_profile
        self._density_levels = density_levels or previous._density_levels

    def debug_snapshot(self) -> dict[str, object]:
        density_levels = None
        if self._density_levels is not None:
            density_levels = self._density_levels
        elif (
            self._density_profile is not None
            and self._density_profile.density is not None
        ):
            density_levels = {
                "image": {
                    "low": self._density_profile.density.image.low,
                    "middle": self._density_profile.density.image.middle,
                    "high": self._density_profile.density.image.high,
                },
                "text": {
                    "low": self._density_profile.density.text.low,
                    "middle": self._density_profile.density.text.middle,
                    "high": self._density_profile.density.text.high,
                },
            }
        return {
            "temperature_c": self._state.temperature_c,
            "d2_status": self._state.d2_status,
            "didian_status": self._state.didian_status,
            "printing": self._state.printing,
            "helper_kind": self._state.helper_kind,
            "density_profile_key": self._state.density_profile_key,
            "last_complete_time": self._state.last_complete_time,
            "last_density_value": self._state.last_density_value,
            "last_single_density_value": self._state.last_single_density_value,
            "last_print_record_copies": self._state.last_print_record_copies,
            "last_print_record_density": self._state.last_print_record_density,
            "last_print_mode_is_text": self._state.last_print_mode_is_text,
            "has_pending_reset_task": self._state.pending_reset_task is not None,
            "density_profile": (
                None
                if self._density_profile is None
                else {"profile_key": self._density_profile.profile_key}
            ),
            "density_levels": density_levels,
        }

    def debug_update(self, **changes: object) -> None:
        for key, value in changes.items():
            if not hasattr(self._state, key):
                raise KeyError(f"Unknown V5G debug field '{key}'")
            setattr(self._state, key, value)

    async def initialize_connection(
        self, session, *, mtu_size: int, timeout: float
    ) -> None:
        _ = mtu_size
        sent = await session.send_control_packet(
            V5G_CONNECT_QUERY_PACKET, timeout=timeout
        )
        if not sent:
            raise RuntimeError("V5G connect query send unavailable")

    async def after_initialize(self, session, *, timeout: float) -> None:
        if not session.can_send_control_packet_wait_notification():
            return
        await session.send_control_packet_wait_notification(
            V5G_TEMPERATURE_QUERY_PACKET,
            label="V5G temperature",
            match=lambda payload: (
                prefixed_packet_opcode(payload, ProtocolFamily.V5G) == 0xD3
            ),
            timeout=min(timeout, 0.4),
            required=False,
        )

    async def stop(self, session) -> None:
        if self._state.pending_reset_task is None:
            return
        self._state.pending_reset_task.cancel()
        self._state.pending_reset_task = None

    def prepare_standard_payload(self, session, data: bytes) -> bytes:
        return self._prepare_v5g_standard_payload(session, data)

    @asynccontextmanager
    async def job_scope(self, session, job, *, timeout: float) -> AsyncIterator[None]:
        """Stop the job when the printer reports that it cannot print."""
        _ = session, job, timeout
        self._state.job_fault = self._state.fault
        self._raise_fault()
        self._state.printing = True
        try:
            with naming_faults(self._raise_fault):
                yield
        finally:
            self._state.printing = False
            self._state.last_complete_time = time.time()

    async def before_write(self, session, *, size: int, timeout: float) -> None:
        _ = session, size, timeout
        if self._state.printing:
            self._raise_fault()

    def _raise_fault(self) -> None:
        status = self._state.job_fault
        if status is not None:
            raise PrinterNotReadyError(
                f"V5G printer status 0x{status:02x}", V5G_FAULT_REASONS[status]
            )

    def handle_notification(self, session, payload: bytes) -> None:
        for packet in self._decoder.feed(payload):
            if packet.opcode == 0xA3:
                self._update_status(session, packet.payload)
            elif packet.opcode == 0xD2:
                self._update_d2_status(session)
            elif packet.opcode == 0xD3:
                self._update_temperature(session, packet.payload)

    def _select_levels(self, *, is_text: bool) -> DensityLevels | None:
        if self._density_levels is not None:
            source = self._density_levels.get("text" if is_text else "image")
            if isinstance(source, Mapping):
                return DensityLevels(
                    low=int(source["low"]),
                    middle=int(source["middle"]),
                    high=int(source["high"]),
                )
        if self._density_profile is None or self._density_profile.density is None:
            return None
        source = (
            self._density_profile.density.text
            if is_text
            else self._density_profile.density.image
        )
        return DensityLevels(low=source.low, middle=source.middle, high=source.high)

    def _prepare_v5g_standard_payload(self, session, data: bytes) -> bytes:
        if len(data) <= 50:
            return data
        packets = split_prefixed_packets(data, ProtocolFamily.V5G)
        if packets is None:
            return data
        density_indexes = [
            index
            for index, packet in enumerate(packets)
            if prefixed_packet_opcode(packet, ProtocolFamily.V5G) == 0xF2
        ]
        if not density_indexes:
            return data
        if self._should_use_continuous_helper(session, packets, density_indexes):
            rewrite_map = self._build_continuous_density_map(
                session, packets, density_indexes
            )
        else:
            rewrite_map = self._build_single_density_map(
                session, packets, density_indexes
            )

        updated = bytearray()
        current_mode_is_text = self._state.last_print_mode_is_text
        last_density_value = self._state.last_density_value
        for index, packet in enumerate(packets):
            opcode = prefixed_packet_opcode(packet, ProtocolFamily.V5G)
            if opcode == 0xBE:
                current_mode_is_text = self._extract_print_mode(session, packet)
            if index in rewrite_map:
                packet = make_packet(
                    0xF2,
                    encode_density_payload(rewrite_map[index]),
                    ProtocolFamily.V5G,
                )
                last_density_value = rewrite_map[index]
            elif opcode == 0xF2:
                current_value = self._extract_density_value(session, packet)
                if current_value is not None:
                    last_density_value = current_value
            updated += packet
        self._state.last_density_value = last_density_value
        self._state.last_print_mode_is_text = current_mode_is_text
        if not rewrite_map:
            return data
        return bytes(updated)

    def _should_use_continuous_helper(
        self, session, packets: list[bytes], density_indexes: list[int]
    ) -> bool:
        if len(density_indexes) <= 4:
            return False
        first_index = density_indexes[0]
        current_mode_is_text = self._mode_before_packet_index(
            session, packets, first_index
        )
        levels = self._select_levels(is_text=current_mode_is_text)
        first_value = self._extract_density_value(session, packets[first_index])
        if levels is None or first_value is None:
            return False
        helper_kind = self._state.helper_kind
        qualifies = (
            helper_kind in {"mx06", "mx10", "pd01"} or first_value >= levels.middle
        )
        if not qualifies:
            return False
        if helper_kind in {"mx10", "pd01"}:
            return True
        return supports_v5g_d2_status(self._state.density_profile_key)

    def _build_single_density_map(
        self, session, packets: list[bytes], density_indexes: list[int]
    ) -> dict[int, int]:
        first_index = density_indexes[0]
        current_mode_is_text = self._mode_before_packet_index(
            session, packets, first_index
        )
        levels = self._select_levels(is_text=current_mode_is_text)
        current_value = self._extract_density_value(session, packets[first_index])
        if current_value is None or levels is None:
            return {}

        adjusted = current_value
        helper_kind = self._state.helper_kind
        recent_completion = (time.time() - self._state.last_complete_time) < 50
        temperature_c = self._state.temperature_c
        if helper_kind == "mx06" and self._state.d2_status and recent_completion:
            adjusted = mx06_single_density_value(
                current_value, self._state.last_single_density_value
            )
        elif helper_kind == "pd01" and temperature_c >= 50:
            adjusted = pd01_single_density_value(temperature_c, levels, current_value)
        elif helper_kind == "mx10" and temperature_c >= 50:
            adjusted = mx10_single_density_value(temperature_c, levels, current_value)

        self._state.last_single_density_value = adjusted
        if adjusted == current_value:
            return {}
        session.report_debug(
            f"V5G single density adjusted mode={'text' if current_mode_is_text else 'image'} "
            f"user={current_value} target={adjusted} temp={self._state.temperature_c}"
        )
        return dict.fromkeys(density_indexes, adjusted)

    def _build_continuous_density_map(
        self,
        session,
        packets: list[bytes],
        density_indexes: list[int],
    ) -> dict[int, int]:
        first_index = density_indexes[0]
        current_mode_is_text = self._mode_before_packet_index(
            session, packets, first_index
        )
        levels = self._select_levels(is_text=current_mode_is_text)
        first_value = self._extract_density_value(session, packets[first_index])
        if levels is None or first_value is None:
            return {}
        helper_kind = self._state.helper_kind
        temperature_c = self._state.temperature_c
        if helper_kind == "mx06":
            plan = mx06_continuous_plan(
                levels,
                first_value,
                last_record_density=self._state.last_print_record_density,
                recent_completion=(time.time() - self._state.last_complete_time) < 50,
            )
        elif helper_kind == "pd01":
            plan = pd01_continuous_plan(temperature_c, levels, first_value)
        elif helper_kind == "mx10":
            plan = mx10_continuous_plan(temperature_c, levels, first_value)
        else:
            plan = V5GContinuousPlan(
                begin_density_value=min(levels.middle, first_value),
                unchanged_packet_count=4,
                minimum_density_value=95,
                update_first_packet=min(levels.middle, first_value) != first_value,
            )

        rewrite_map: dict[int, int] = {}
        leading_value = (
            plan.begin_density_value if plan.update_first_packet else first_value
        )
        leading_count = min(len(density_indexes), plan.unchanged_packet_count)
        for density_index in density_indexes[:leading_count]:
            current_value = self._extract_density_value(session, packets[density_index])
            if current_value != leading_value:
                rewrite_map[density_index] = leading_value

        remaining = max(0, len(density_indexes) - plan.unchanged_packet_count)
        sequence: list[int] = []
        if remaining > 0:
            if helper_kind == "pd01":
                sequence = pd01_continuous_series(leading_value, remaining)
            elif helper_kind == "mx10":
                sequence = mx10_continuous_series(
                    leading_value,
                    remaining,
                    minimum_value=plan.minimum_density_value,
                )
            else:
                sequence = v5g_continuous_series(
                    leading_value,
                    remaining,
                    clamp_low_70=plan.clamp_low_70,
                )

        for offset, density_index in enumerate(
            density_indexes[plan.unchanged_packet_count :]
        ):
            if offset >= len(sequence):
                break
            current_value = self._extract_density_value(session, packets[density_index])
            if current_value != sequence[offset]:
                rewrite_map[density_index] = sequence[offset]

        final_density = sequence[-1] if sequence else leading_value
        self._state.last_print_record_copies = len(density_indexes)
        self._state.last_print_record_density = final_density
        session.report_debug(
            f"V5G continuous density helper kind={self._state.helper_kind} "
            f"count={len(density_indexes)} first={leading_value} temp={self._state.temperature_c}"
        )
        return rewrite_map

    def _mode_before_packet_index(
        self, session, packets: list[bytes], packet_index: int
    ) -> bool:
        is_text = self._state.last_print_mode_is_text
        for packet in packets[:packet_index]:
            if prefixed_packet_opcode(packet, ProtocolFamily.V5G) == 0xBE:
                is_text = self._extract_print_mode(session, packet)
        return is_text

    @staticmethod
    def _extract_density_value(session, packet: bytes) -> int | None:
        payload = prefixed_packet_payload(packet, ProtocolFamily.V5G)
        if payload is None or len(payload) != 2:
            return None
        return decode_density_payload(payload)

    @staticmethod
    def _extract_print_mode(session, packet: bytes) -> bool:
        payload = prefixed_packet_payload(packet, ProtocolFamily.V5G)
        if not payload:
            return False
        return payload[0] == 0x01

    def _update_status(self, session, raw: bytes) -> None:
        if not raw:
            return
        status = raw[0]
        if status in V5G_FAULT_REASONS:
            if self._state.fault != status:
                session.report_warning(
                    short="V5G printer reported a fault",
                    detail=f"{V5G_FAULT_REASONS[status]} (status 0x{status:02x})",
                )
            self._state.fault = status
            # The first fault of a job stands, even if the printer recovers.
            if self._state.printing and self._state.job_fault is None:
                self._state.job_fault = status
        elif status == 0x00:
            self._state.fault = None
        if status == 0x00:
            self._state.didian_status = False
        elif status == 0x08:
            self._state.didian_status = True
        elif status == 0x04:
            self._state.d2_status = True
        session.report_debug(
            f"V5G status status=0x{status:02x} didian={self._state.didian_status} d2={self._state.d2_status}"
        )

    def _update_d2_status(self, session) -> None:
        self._state.d2_status = True
        session.report_debug("V5G D2 status received")

    def _update_temperature(self, session, raw: bytes) -> None:
        if not raw:
            return
        previous = self._state.temperature_c
        self._state.temperature_c = -1 if raw[0] == 0xFF else raw[0]
        if (
            self._state.helper_kind == "pd01"
            and not self._state.printing
            and (
                self._state.temperature_c == -1
                or (
                    previous >= 0
                    and self._state.temperature_c < previous
                    and self._state.temperature_c <= 60
                )
            )
        ):
            self._schedule_density_reset(session, 120)
        session.report_debug(f"V5G temperature={self._state.temperature_c}")

    def _schedule_density_reset(self, session, value: int) -> None:
        if (
            self._state.pending_reset_task is not None
            and not self._state.pending_reset_task.done()
        ):
            return
        if not session.can_send_control_packet():
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._state.pending_reset_task = loop.create_task(
            self._send_density_reset(session, value)
        )
        self._state.pending_reset_task.add_done_callback(
            lambda _task: setattr(self._state, "pending_reset_task", None)
        )

    async def _send_density_reset(self, session, value: int) -> None:
        packet = make_packet(
            0xF2,
            encode_density_payload(value),
            ProtocolFamily.V5G,
        )
        await session.send_control_packet(packet, timeout=0.2)
        self._state.last_density_value = value
