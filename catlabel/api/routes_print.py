import io
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from PIL import Image
from pydantic import BaseModel, Field

from ..core.database import engine
from ..core.resource_limits import (
    MAX_BATCH_RECORDS,
    MAX_PRINT_COPIES,
    MAX_PRINT_JOBS,
    ResourceLimitError,
    batch_record_count,
    validate_render_budget,
)
from ..core.threads import run_in_thread
from ..rendering.image_payload import decode_image_payloads
from ..rendering.owned_decode import decode_owned
from ..rendering.paper_layout import shrink_image
from ..rendering.renderer import image_to_bw_pixels
from ..rendering.template import (
    RenderBusyError,
    RendererStoppedError,
    render_via_browser_async,
)
from ..services import print_executor
from ..services import printers as printer_service
from ..services.printers import PrinterProfileUpdate, ServiceError

router = APIRouter(tags=["Print"])
logger = logging.getLogger(__name__)


def _render_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, (RenderBusyError, RendererStoppedError)):
        status_code = 503
    elif isinstance(exc, TimeoutError):
        status_code = 504
    elif isinstance(exc, ResourceLimitError):
        status_code = 422
    else:
        status_code = 500
    return HTTPException(
        status_code=status_code,
        detail={
            "message": str(exc),
            "stage": "render",
            "delivery_uncertain": False,
        },
    )


class PrintRequest(BaseModel):
    mac_address: str
    variables: dict[str, str] = Field(default_factory=dict)


class DirectPrintRequest(BaseModel):
    mac_address: str
    canvas_state: dict[str, Any]
    variables: dict[str, str] = Field(default_factory=dict)
    dither: bool = True


class BatchPrintRequest(BaseModel):
    mac_address: str
    canvas_state: dict[str, Any]
    copies: int = Field(default=1, strict=True, ge=1, le=MAX_PRINT_COPIES)
    variables_list: list[dict[str, str]] = Field(
        default_factory=list, max_length=MAX_BATCH_RECORDS
    )
    variables_matrix: dict[str, list[str]] | None = None
    dither: bool = True


class ImagePrintRequest(BaseModel):
    mac_address: str
    images: list[str] = Field(max_length=MAX_PRINT_JOBS)
    split_mode: bool = False
    is_rotated: bool = False
    dither: bool = True


class PrintPreviewRequest(BaseModel):
    image: str
    dither: bool = True
    scale: float = Field(
        default=1, gt=0, le=1, description="How much the printer shrinks the label."
    )


@router.get("/api/printers/supported_models")
def get_supported_models():
    return printer_service.get_supported_models()


@router.get("/api/printers/model/{name}")
def get_printer_model_info(name: str):
    return printer_service.get_printer_model_info(name)


@router.get("/api/printers/scan")
async def scan_printers():
    try:
        return await printer_service.scan_printers(db_engine=engine)
    except ServiceError as exc:
        raise _service_http_error(exc) from exc


@router.get("/api/printers/{mac_address}/profile")
def get_printer_profile(mac_address: str):
    return printer_service.get_printer_profile(mac_address, db_engine=engine)


@router.put("/api/printers/{mac_address}/profile")
def update_printer_profile(mac_address: str, update: PrinterProfileUpdate):
    try:
        return printer_service.update_printer_profile(
            mac_address,
            update,
            db_engine=engine,
        )
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _service_http_error(exc: ServiceError) -> HTTPException:
    detail = exc.detail
    if isinstance(detail, dict) and detail.get("error_id"):
        cause = exc.cause
        exc_info = (
            (type(cause), cause, cause.__traceback__) if cause is not None else None
        )
        logger.error(
            "Print job %s failed during %s: %s%s",
            detail.get("error_id"),
            detail.get("stage", "print"),
            detail.get("message", str(exc)),
            f" ({detail['error']})" if detail.get("error") else "",
            exc_info=exc_info,
        )
    return HTTPException(status_code=exc.status_code, detail=detail)


async def execute_owned_print_jobs(
    mac_address: str,
    prepare: Callable[[], Awaitable[list[Image.Image]]],
    split_mode: bool = False,
    dither: bool = True,
) -> dict[str, Any]:
    try:
        return await print_executor.execute_owned_print_jobs(
            mac_address, prepare, split_mode, dither=dither, db_engine=engine
        )
    except ServiceError as exc:
        raise _service_http_error(exc) from exc


@router.post("/api/print/direct")
async def print_direct(request: DirectPrintRequest):
    try:
        validate_render_budget(request.canvas_state, records=1, copies=1)
    except ResourceLimitError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    split_mode = request.canvas_state.get("splitMode", False)

    async def prepare() -> list[Image.Image]:
        try:
            return await render_via_browser_async(
                request.canvas_state,
                [request.variables or {}],
                1,
            )
        except Exception as exc:
            raise _render_http_error(exc) from exc

    receipt = await execute_owned_print_jobs(
        request.mac_address, prepare, split_mode, dither=request.dither
    )
    return {**receipt, "mac_address": request.mac_address}


@router.post("/api/print/batch")
async def print_batch(request: BatchPrintRequest):
    try:
        records = batch_record_count(request.variables_list, request.variables_matrix)
        validate_render_budget(
            request.canvas_state, records=records, copies=request.copies
        )
    except ResourceLimitError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    split_mode = request.canvas_state.get("splitMode", False)

    variables_collection = []
    if request.variables_list:
        variables_collection.extend(request.variables_list)

    if request.variables_matrix:
        import itertools

        keys = list(request.variables_matrix.keys())
        values = list(request.variables_matrix.values())
        for combination in itertools.product(*values):
            variables_collection.append(dict(zip(keys, combination, strict=True)))

    if not variables_collection:
        variables_collection = [{}]

    async def prepare() -> list[Image.Image]:
        try:
            return await render_via_browser_async(
                request.canvas_state,
                variables_collection,
                request.copies,
            )
        except Exception as exc:
            raise _render_http_error(exc) from exc

    return await execute_owned_print_jobs(
        request.mac_address, prepare, split_mode, dither=request.dither
    )


@router.post("/api/print/preview")
async def preview_print(request: PrintPreviewRequest) -> Response:
    """Show a label in black and white, as the print head draws it."""

    def draw() -> bytes:
        with (
            decode_image_payloads([request.image])[0] as image,
            shrink_image(image, request.scale) as label,
        ):
            pixels = image_to_bw_pixels(label, dither=request.dither)
            size = label.size
        drawn = Image.frombytes("L", size, pixels).point(lambda dot: 0 if dot else 255)
        output = io.BytesIO()
        drawn.convert("1").save(output, format="PNG")
        return output.getvalue()

    try:
        return Response(await run_in_thread(draw), media_type="image/png")
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/api/print/images")
async def print_images_direct(request: ImagePrintRequest):
    if not request.images:
        return {"status": "empty", "submitted": 0, "physical_completion": "unverified"}

    async def prepare() -> list[Image.Image]:
        try:
            return await decode_owned(
                lambda: decode_image_payloads(request.images, rotate=request.is_rotated)
            )
        except ResourceLimitError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail="Invalid image payload supplied."
            ) from exc

    return await execute_owned_print_jobs(
        request.mac_address,
        prepare,
        request.split_mode,
        dither=request.dither,
    )
