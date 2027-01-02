# TiMini-Print
# Copyright 2026 Daniel Banecki
# Licensed under the Apache License, Version 2.0. See LICENSE for the full terms.
# Ported from Dejniel/TiMini-Print at f676917257b5d1f869e0f13beff03785258e2a2e:
# timiniprint/protocol/families/yk_astra_p1/core.py
# The HP6-C follows 361af97b7559fd7c8f77323b66ccd6a9388b6b44.
# Local adaptation: one function for each printer instead of recipe tables.

from __future__ import annotations

import struct

from ...raster import PixelFormat, RasterBuffer
from ..plan import ProtocolPlan
from ..steps import ProtocolStep
from ..types import ImageEncoding, ImagePipelineConfig, PaperMode
from .base import PrintJobRequest, ProtocolBehavior
from .yk_common import SEQUENCE_MODULUS, pack_yk_frame

_HEAD_WIDTH = 96
_ROW_BYTES = _HEAD_WIDTH // 8
_S001_ROWS_PER_FRAME = 4
_S001_LEFT_PADDING = 6
_HP6_ROWS_PER_FRAME = 24
# When an HP6-C starts to print a label, its first rows have passed the head already:
# four of them, and 1.5% of the length of the label.
_HP6_LABEL_OFFSET = -4
_HP6_LABEL_RATIO = 1.030
HP6_VARIANT = "xeasylabel_hp6_c"

_RASTER = 0x00
_FEED_FORWARD = 0x02
_FEED_SPECIAL = 0x03
_FEED_BACKWARD = 0x04
_DENSITY = 0x09
_SPEED = 0x0A
_PAPER_TYPE = 0x28

_PAPER_CODES = {
    PaperMode.PLAIN: 0,
    PaperMode.TAG: 1,
    PaperMode.BLACK_TAG: 2,
}


def build_job(request: PrintJobRequest) -> ProtocolPlan:
    if request.image_pipeline.encoding is not ImageEncoding.YK_ASTRA_P1_RAW:
        raise ValueError(
            "Unsupported YK Astra P1 image encoding: "
            f"{request.image_pipeline.encoding.value}"
        )
    if not request.protocol_variant:
        raise ValueError("YK Astra P1 requires an explicit protocol variant")
    if request.protocol_variant == "s001":
        return ProtocolPlan.stream(b"".join(_s001_frames(request)))
    if request.protocol_variant == HP6_VARIANT:
        # The runtime numbers the frames and looks for a fault before each one.
        return ProtocolPlan.sequence(
            tuple(
                ProtocolStep.send("YK Astra P1 frame", frame)
                for frame in _hp6_frames(request)
            )
        )
    raise ValueError(
        f"Unsupported YK Astra P1 protocol variant: {request.protocol_variant}"
    )


def _s001_frames(request: PrintJobRequest) -> list[bytes]:
    raster = request.require_raster(PixelFormat.BW1)
    speed = _uint8(request.speed, "speed")
    density = _uint8(9 if request.density is None else request.density, "density")
    paper_code = _paper_code(request.paper_mode)
    raster_bytes = _pack_raster(
        raster, _S001_LEFT_PADDING + max(0, request.left_padding_pixels)
    )

    packets: list[bytes] = []
    sequence = 0

    def add(command: int, payload: bytes = b"") -> None:
        nonlocal sequence
        packets.append(pack_yk_frame(command, payload, sequence=sequence))
        sequence = (sequence + 1) % SEQUENCE_MODULUS

    if request.is_first_page:
        add(_SPEED, bytes((speed,)))
        add(_DENSITY, bytes((density,)))
        add(_PAPER_TYPE, bytes((0x01, paper_code)))

        if paper_code == 0:
            add(_FEED_BACKWARD, (12).to_bytes(2, "little"))
        else:
            add(_FEED_SPECIAL, b"\x02" + (800).to_bytes(2, "little"))

    if paper_code != 0:
        add(_FEED_FORWARD, (2).to_bytes(2, "little"))

    frame_bytes = _ROW_BYTES * _S001_ROWS_PER_FRAME
    for offset in range(0, len(raster_bytes), frame_bytes):
        add(_RASTER, raster_bytes[offset : offset + frame_bytes])

    if paper_code == 0:
        add(_FEED_FORWARD, (52).to_bytes(2, "little"))
        if request.is_last_page:
            add(_FEED_FORWARD, (12).to_bytes(2, "little"))
    else:
        final_mode = 0x01 if request.is_last_page else 0x00
        add(_FEED_SPECIAL, bytes((final_mode,)) + (800).to_bytes(2, "little"))

    return packets


def _hp6_frames(request: PrintJobRequest) -> list[bytes]:
    raster = request.require_raster(PixelFormat.BW1)
    speed = _uint8(request.speed, "speed")
    density = _uint8(9 if request.density is None else request.density, "density")
    paper = PaperMode.PLAIN if request.paper_mode is None else request.paper_mode
    if paper not in (PaperMode.PLAIN, PaperMode.TAG):
        raise ValueError(f"The HP6-C does not support paper mode: {paper.value}")
    is_roll = paper is PaperMode.PLAIN
    data = _pack_raster(raster, max(0, request.left_padding_pixels))

    frames = [(_SPEED, bytes((speed,))), (_DENSITY, bytes((density,)))]
    if request.is_first_page:
        start = (0x12, 32) if is_roll else (0x02, 800)
        frames.append((_FEED_SPECIAL, _feed(*start)))
    if not is_roll:
        passed = -_hp6_label_offset(raster.height)
        data = data[min(passed, raster.height - 1) * _ROW_BYTES :]
    frame_bytes = _ROW_BYTES * _HP6_ROWS_PER_FRAME
    frames += [
        (_RASTER, data[offset : offset + frame_bytes])
        for offset in range(0, len(data), frame_bytes)
    ]
    if not is_roll:
        frames.append((_FEED_SPECIAL, _feed(int(request.is_last_page), 800)))
    elif request.is_last_page:
        frames.append((_FEED_SPECIAL, _feed(0x11, 32)))
        frames.append((_FEED_FORWARD, (8).to_bytes(2, "little")))
    else:
        frames.append((_FEED_FORWARD, (80).to_bytes(2, "little")))
    return [
        pack_yk_frame(command, payload, sequence=number % SEQUENCE_MODULUS)
        for number, (command, payload) in enumerate(frames, start=1)
    ]


def _feed(mode: int, dots: int) -> bytes:
    return bytes((mode,)) + dots.to_bytes(2, "little")


def _hp6_label_offset(height: int) -> int:
    """Return the first row to print, below zero, in the maker's 32-bit floats."""

    def single(value: float) -> float:
        return struct.unpack("<f", struct.pack("<f", value))[0]

    ratio = single(1.0 - single(_HP6_LABEL_RATIO))
    return int(single(single(single(ratio * height) / 2) + _HP6_LABEL_OFFSET))


def _paper_code(paper_mode: PaperMode | None) -> int:
    mode = PaperMode.TAG if paper_mode is None else paper_mode
    try:
        return _PAPER_CODES[mode]
    except KeyError as exc:
        raise ValueError(
            f"YK Astra P1 does not support paper mode: {mode.value}"
        ) from exc


def _pack_raster(raster: RasterBuffer, padding: int) -> bytes:
    raster.validate()
    if padding + raster.width > _HEAD_WIDTH:
        raise ValueError(
            f"YK Astra P1 raster width {raster.width}px plus {padding}px padding "
            f"exceeds {_HEAD_WIDTH}px head"
        )

    pixels = list(raster.pixels)
    packed = bytearray()
    for row in range(raster.height):
        row_bits = bytearray(_ROW_BYTES)
        source_offset = row * raster.width
        for column in range(raster.width):
            if pixels[source_offset + column]:
                bit = padding + column
                row_bits[bit >> 3] |= 0x80 >> (bit & 0x07)
        packed.extend(row_bits)
    return bytes(packed)


def _uint8(value: int, label: str) -> int:
    if not 0 <= value <= 0xFF:
        raise ValueError(f"YK Astra P1 {label} must fit in uint8")
    return value


def _supported_paper_modes(variant: str | None) -> tuple[PaperMode, ...]:
    if variant == HP6_VARIANT:
        return (PaperMode.PLAIN, PaperMode.TAG)
    return tuple(_PAPER_CODES)


BEHAVIOR = ProtocolBehavior(
    default_image_pipeline=ImagePipelineConfig(
        formats=(PixelFormat.BW1,),
        encoding=ImageEncoding.YK_ASTRA_P1_RAW,
    ),
    image_encoding_support={
        ImageEncoding.YK_ASTRA_P1_RAW: (PixelFormat.BW1,),
    },
    supported_protocol_variants=("s001", HP6_VARIANT),
    supported_paper_modes=(PaperMode.PLAIN, PaperMode.TAG, PaperMode.BLACK_TAG),
    supported_paper_modes_resolver=_supported_paper_modes,
    job_builder=build_job,
)
