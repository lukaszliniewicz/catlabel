from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from ...raster import PixelFormat, RasterBuffer, RasterSet
from ..family import ProtocolFamily, ProtocolSpec
from ..plan import ProtocolPlan
from ..runtime import RuntimePrintCapabilities
from ..types import ImageEncoding, ImagePipelineConfig, PageFlow, PaperMode

FamilyJobBuilder = Callable[["PrintJobRequest"], "bytes | ProtocolPlan"]
PaperModeResolver = Callable[[str | None], tuple[PaperMode, ...]]
PrintControlResolver = Callable[[str | None], tuple[str, ...]]


@dataclass(frozen=True, kw_only=True)
class ProtocolBehavior:
    job_builder: FamilyJobBuilder
    implemented: bool = True
    default_image_pipeline: ImagePipelineConfig = field(
        default_factory=lambda: ImagePipelineConfig(
            formats=(PixelFormat.BW1,),
            encoding=ImageEncoding.LEGACY_RAW,
        )
    )
    image_encoding_support: Mapping[ImageEncoding, tuple[PixelFormat, ...]] = field(
        default_factory=dict
    )
    supported_protocol_variants: tuple[str, ...] = ()
    supported_paper_modes: tuple[PaperMode, ...] = ()
    supported_paper_modes_resolver: PaperModeResolver | None = None
    # What a job carries of these: "speed", "feed", "darkness" (the level from 1
    # to 5 itself), "heat" and "density" (the model's values for that level).
    # None leaves the controls to the vendor manifest.
    print_controls: tuple[str, ...] | PrintControlResolver | None = None

    def print_controls_for(self, variant: str | None) -> tuple[str, ...] | None:
        if callable(self.print_controls):
            return self.print_controls(variant)
        return self.print_controls


@dataclass(frozen=True)
class PrintJobRequest:
    raster_set: RasterSet
    image_pipeline: ImagePipelineConfig
    is_text: bool
    speed: int
    energy: int
    blackening: int
    lsb_first: bool
    protocol_family: ProtocolFamily
    protocol_variant: str | None
    feed_padding: int | None  # Lines after the label; None is the model's own feed.
    dev_dpi: int
    can_print_label: bool = False
    density: int | None = None
    post_print_feed_count: int = 2
    paper_mode: PaperMode | None = None
    page_index: int = 1
    page_count: int = 1
    left_padding_pixels: int = 0
    one_length: int = 0
    a4xii: bool = False
    a4_sheet_max_height: int | None = None
    runtime_capabilities: RuntimePrintCapabilities | None = None
    page_flow: PageFlow = PageFlow.PAGED

    def __post_init__(self) -> None:
        if not isinstance(self.page_flow, PageFlow):
            object.__setattr__(self, "page_flow", PageFlow(self.page_flow))

    def require_raster(self, pixel_format: PixelFormat) -> RasterBuffer:
        return self.raster_set.require(pixel_format)

    @property
    def default_raster(self) -> RasterBuffer:
        return self.require_raster(self.image_pipeline.default_format)

    @property
    def width(self) -> int:
        return self.default_raster.width

    @property
    def height(self) -> int:
        return self.default_raster.height

    @property
    def is_first_page(self) -> bool:
        return self.page_index <= 1

    @property
    def is_last_page(self) -> bool:
        return self.page_index >= self.page_count

    @property
    def starts_media_page(self) -> bool:
        return self.page_flow is PageFlow.PAGED or self.is_first_page

    @property
    def ends_media_page(self) -> bool:
        return self.page_flow is PageFlow.PAGED or self.is_last_page


@dataclass(frozen=True)
class ProtocolDefinition:
    spec: ProtocolSpec
    behavior: ProtocolBehavior
