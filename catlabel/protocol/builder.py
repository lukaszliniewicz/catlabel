from __future__ import annotations

from .families import PrintJobRequest, get_protocol_behavior
from .plan import ProtocolPlan


def build_plan(request: PrintJobRequest) -> ProtocolPlan:
    """Turn one page into the commands of the printer's protocol."""
    _validate_request(request)
    plan = get_protocol_behavior(request.protocol_family).job_builder(request)
    return plan if isinstance(plan, ProtocolPlan) else ProtocolPlan.stream(plan)


def _validate_request(request: PrintJobRequest) -> None:
    request.raster_set.validate()
    behavior = get_protocol_behavior(request.protocol_family)
    if behavior.supported_paper_modes_resolver is not None:
        supported_paper_modes = behavior.supported_paper_modes_resolver(
            request.protocol_variant
        )
    else:
        supported_paper_modes = behavior.supported_paper_modes
    if (
        request.paper_mode is not None
        and request.paper_mode not in supported_paper_modes
    ):
        raise ValueError(
            f"{request.protocol_family.value} does not support paper mode {request.paper_mode.value}"
        )
    supported_by_encoding = behavior.image_encoding_support.get(
        request.image_pipeline.encoding
    )
    if supported_by_encoding is None:
        raise ValueError(
            f"{request.protocol_family.value} does not support image encoding "
            f"{request.image_pipeline.encoding.value}"
        )
    supported_formats = {
        pixel_format
        for formats in behavior.image_encoding_support.values()
        for pixel_format in formats
    }
    for pixel_format in request.image_pipeline.formats:
        if pixel_format not in supported_formats:
            raise ValueError(
                f"{request.protocol_family.value} does not support raster format "
                f"{pixel_format.value}"
            )
    if request.image_pipeline.default_format not in supported_by_encoding:
        raise ValueError(
            f"{request.protocol_family.value} image encoding "
            f"{request.image_pipeline.encoding.value} does not support "
            f"{request.image_pipeline.default_format.value}"
        )
    request.require_raster(request.image_pipeline.default_format)
