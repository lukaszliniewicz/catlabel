from __future__ import annotations

from ...raster import PixelFormat
from ..compression import compress_lzo1x_1
from ..encoding import pack_line
from ..packet import make_packet
from ..plan import ProtocolPlan
from ..steps import ProtocolStep
from ..types import ImageEncoding, ImagePipelineConfig
from .base import PrintJobRequest, ProtocolBehavior


def _hex_bytes(value: str) -> bytes:
    return bytes.fromhex(value)


V5C_CONNECT_INIT_PACKET = _hex_bytes("5688AA0001000000FF")
V5C_QUERY_STATUS_PACKET = _hex_bytes("5688A10001000000FF")
# Fixed bytes, as in TiMini-Print: 01 stands where the checksum would be 07.
V5C_PRINT_START_PACKET = _hex_bytes("5688A30001000101FF")
V5C_NOTIFY_PAUSE = _hex_bytes("5688A70101000107FF")
V5C_NOTIFY_RESUME = _hex_bytes("5688A70101000000FF")
# Compressed V5C jobs are emitted in 20-row bands.
_V5C_BAND_ROWS = 20


def _settings_payload(blackening: int, encoding: ImageEncoding) -> bytes:
    level = max(1, min(5, blackening))
    # The protocol exposes only three density states even though the user-level
    # blackening setting has five steps.
    if level <= 2:
        density = 0x01
    elif level >= 4:
        density = 0x03
    else:
        density = 0x02
    mode = 0x02 if encoding is ImageEncoding.V5C_A5 else 0x01
    return bytes([density, mode])


def _a5_payload(raw_block: bytes) -> bytes:
    compressed = compress_lzo1x_1(raw_block)
    return (
        len(raw_block).to_bytes(2, "little")
        + len(compressed).to_bytes(2, "little")
        + compressed
    )


def _build_a4_frames(request: PrintJobRequest) -> bytes:
    raster = request.require_raster(PixelFormat.BW1)
    job = bytearray()
    height = raster.height
    for row in range(height):
        line = raster.pixels[row * raster.width : (row + 1) * raster.width]
        job += make_packet(
            0xA4, pack_line(line, lsb_first=True), request.protocol_family
        )
    return bytes(job)


def _build_a5_frames(request: PrintJobRequest) -> bytes:
    gray_raster = request.default_raster
    if gray_raster.pixel_format not in (PixelFormat.GRAY4, PixelFormat.GRAY8):
        raise ValueError("V5C compressed jobs require GRAY4 or GRAY8 source raster")

    height = gray_raster.height
    job = bytearray()
    for row in range(0, height, _V5C_BAND_ROWS):
        rows = min(_V5C_BAND_ROWS, height - row)
        block = gray_raster.slice_rows(row, rows).packed_bytes()
        payload = _a5_payload(block)
        job += make_packet(0xA5, payload, request.protocol_family)
    return bytes(job)


def build_job(request: PrintJobRequest) -> ProtocolPlan:
    if request.width % 8 != 0:
        raise ValueError("Width must be divisible by 8")

    setup = b"".join(
        (
            make_packet(
                0xA2,
                _settings_payload(request.blackening, request.image_pipeline.encoding),
                request.protocol_family,
            ),
            V5C_PRINT_START_PACKET,
        )
    )
    raster = (
        _build_a5_frames(request)
        if request.image_pipeline.encoding == ImageEncoding.V5C_A5
        else _build_a4_frames(request)
    )
    finalize = (
        make_packet(0xA6, bytes([0x30, 0x00]), request.protocol_family)
        + V5C_QUERY_STATUS_PACKET
    )
    return ProtocolPlan.sequence(
        (
            ProtocolStep.send("V5C setup", setup),
            ProtocolStep.send("V5C raster", raster),
            ProtocolStep.send("V5C finalize", finalize),
        )
    )


BEHAVIOR = ProtocolBehavior(
    default_image_pipeline=ImagePipelineConfig(
        formats=(PixelFormat.BW1, PixelFormat.GRAY4, PixelFormat.GRAY8),
        encoding=ImageEncoding.V5C_A4,
    ),
    image_encoding_support={
        ImageEncoding.V5C_A4: (PixelFormat.BW1,),
        ImageEncoding.V5C_A5: (PixelFormat.GRAY4, PixelFormat.GRAY8),
    },
    job_builder=build_job,
    print_controls=("darkness",),
)
