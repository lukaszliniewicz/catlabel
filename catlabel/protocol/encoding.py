from __future__ import annotations

from collections.abc import Sequence

from .family import ProtocolFamily
from .packet import make_packet
from .types import ImageEncoding


def encode_run(color: int, count: int) -> list[int]:
    """Encode a single RLE run for 1-bit data."""
    out: list[int] = []
    while count > 127:
        out.append((color << 7) | 127)
        count -= 127
    if count > 0:
        out.append((color << 7) | count)
    return out


def rle_encode_line(line: list[int]) -> list[int]:
    """RLE-encode a 1-bit pixel line (0/1 values)."""
    if not line:
        return []
    runs: list[int] = []
    prev = line[0]
    count = 1
    has_black = 1 if prev else 0
    for pix in line[1:]:
        if pix:
            has_black = 1
        if pix == prev:
            count += 1
        else:
            runs.extend(encode_run(prev, count))
            prev = pix
            count = 1
    if has_black:
        runs.extend(encode_run(prev, count))
    if not runs:
        runs.extend(encode_run(prev, count))
    return runs


_BINARY_DIGITS = b"0" + b"1" * 255


def pack_line(line: Sequence[int], lsb_first: bool) -> bytes:
    """Pack a 1-bit line into bytes, with selectable bit order."""
    size = (len(line) + 7) // 8
    if size == 0:
        return b""
    digits = bytes(line).translate(_BINARY_DIGITS).ljust(size * 8, b"0")
    if lsb_first:
        return int(digits[::-1], 2).to_bytes(size, "little")
    return int(digits, 2).to_bytes(size, "big")


def build_line_packets(
    pixels: list[int],
    width: int,
    speed: int,
    image_encoding: ImageEncoding,
    lsb_first: bool,
    protocol_family: ProtocolFamily | str,
    line_feed_every: int,
) -> bytes:
    """Build data packets for all lines of a raster image."""
    if width % 8 != 0:
        raise ValueError("Width must be divisible by 8")
    height = len(pixels) // width
    width_bytes = width // 8
    out = bytearray()
    for row in range(height):
        line = pixels[row * width : (row + 1) * width]
        if image_encoding == ImageEncoding.LEGACY_RLE:
            rle = rle_encode_line(line)
            if len(rle) <= width_bytes:
                out += make_packet(0xBF, bytes(rle), protocol_family)
            else:
                raw = pack_line(line, lsb_first)
                out += make_packet(0xA2, raw, protocol_family)
        elif image_encoding == ImageEncoding.LEGACY_RAW:
            raw = pack_line(line, lsb_first)
            out += make_packet(0xA2, raw, protocol_family)
        else:
            raise ValueError(
                f"Unsupported legacy image encoding: {image_encoding.value}"
            )
        if line_feed_every and (row + 1) % line_feed_every == 0:
            out += make_packet(0xBD, bytes([speed & 0xFF]), protocol_family)
    return bytes(out)
