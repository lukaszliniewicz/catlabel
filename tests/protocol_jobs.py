"""Build the job of one black and white page in a few words."""

from collections.abc import Sequence
from typing import Any

from catlabel.protocol.builder import build_plan
from catlabel.protocol.families import PrintJobRequest
from catlabel.raster import RasterBuffer, RasterSet


def build_job(pixels: Sequence[int], width: int, **request: Any) -> bytes:
    page: dict[str, Any] = {
        "is_text": False,
        "speed": 20,
        "energy": 0,
        "blackening": 3,
        "lsb_first": True,
        "protocol_variant": None,
        "feed_padding": 0,
        "dev_dpi": 203,
    }
    raster = RasterSet.from_single(RasterBuffer(pixels=pixels, width=width))
    return build_plan(PrintJobRequest(raster_set=raster, **(page | request))).payload
