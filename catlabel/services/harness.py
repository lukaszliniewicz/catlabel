"""Shared design/preview/print-plan workflows, independent of MCP and REST."""

from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any, cast

from PIL import Image
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from ..core.models import LabelPreset, Settings
from ..core.paths import FONTS_DIRECTORY, FRONTEND_DIRECTORY
from ..core.resource_limits import (
    MAX_IMAGE_BYTES,
    MAX_REQUEST_BYTES,
    MAX_UPLOAD_BYTES,
    validate_render_budget,
)
from ..core.threads import run_in_thread
from ..rendering.image_payload import decode_image_payloads
from ..rendering.owned_decode import decode_owned
from ..rendering.template import render_via_browser_async
from . import printers, projects
from .artifacts import ArtifactStore
from .documents import (
    canonical_bytes,
    content_hash,
    create_document,
    normalize_document,
)
from .print_executor import execute_owned_print_jobs
from .print_jobs import PrintJobCoordinator
from .uploads import convert_uploaded_pdf

JsonObject = dict[str, Any]

# Raise this when stored previews no longer match what _execute expects.
RENDER_CONTRACT = 2


def _png(image: Image.Image) -> bytes:
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _require_printer_resolution(document: JsonObject, printer: JsonObject) -> None:
    """Refuse a design that the printer would print at another size."""
    design_dpi, printer_dpi = document["dpi"], printer.get("dpi")
    if printer_dpi and abs(design_dpi / printer_dpi - 1) > 0.02:
        raise ValueError(
            f"This design is made for {design_dpi:g} dpi, but the printer has "
            f"{printer_dpi:g} dpi and would print it at {design_dpi / printer_dpi:.0%} "
            f"of its size. Use set_geometry with dpi={printer_dpi:g}, then make a new "
            "preview."
        )


def _fit_warnings(
    document: JsonObject,
    printer: JsonObject,
    paper_key: str | None,
    paper_mode: str | None = None,
) -> list[str]:
    """Say what happens to a label that is larger than what the printer prints."""
    papers = cast(list[JsonObject], printer.get("papers") or [])
    paper: JsonObject = [
        *(paper for paper in papers if paper["key"] == paper_key),
        *(paper for paper in papers if paper["paper_mode"] == paper_mode),
        *papers,
        {},
    ][0]
    # Some papers are fed sideways, which turns the label once more.
    is_turned = bool(document["isRotated"]) != (paper.get("rotation", 0) % 180 != 0)
    across, along = document["width"], document["height"]
    if is_turned:
        across, along = along, across
    head: int | None = paper.get("width_px") or printer.get("width_px")
    length: int | None = paper.get("height_px")
    if not head:
        return []

    def mm(dots: int) -> str:
        return f"{dots * 25.4 / document['dpi']:.1f} mm"

    size = f"The label is {mm(across)} across, and the printer prints {mm(head)}."
    if across > max(head, printer.get("label_width_px") or 0) and document["splitMode"]:
        if length or printer.get("media_type") == "pre-cut":
            raise ValueError(
                f"{size} Labels of a fixed size cannot be printed in strips. Use "
                "set_geometry with split_mode=false, or a size that fits."
            )
        return [f"{size} It prints as {-(-across // head)} strips."]
    if length and along > length:
        size = (
            f"The label is {mm(across)} by {mm(along)}, and this paper takes "
            f"{mm(head)} by {mm(length)}."
        )
    elif across <= head:
        return []
    elif across <= (printer.get("label_width_px") or 0):
        return [f"{size} The margins along both edges stay blank."]
    scale = min(head / across, length / along if length else 1)
    return [
        f"{size} It will shrink to {scale:.0%} of its size. Choose a preset for "
        "this printer, or change is_rotated if the label reads along the roll."
    ]


class HarnessServices:
    def __init__(
        self, db_engine: Engine, artifacts: ArtifactStore, *, principal: str
    ) -> None:
        self.engine = db_engine
        self.artifacts = artifacts
        self.principal = principal
        self.jobs = PrintJobCoordinator(db_engine, artifacts, self._execute)

    def get_design(self, design_id: int) -> JsonObject:
        return projects.get_project_document(design_id, db_engine=self.engine)

    def export_design(self, design_id: int) -> JsonObject:
        design = self.get_design(design_id)
        document = copy.deepcopy(design["canvas_state"])
        stack = list(document.get("items", []))
        embedded_bytes = 0
        while stack:
            element = stack.pop()
            src = element.get("src")
            if isinstance(src, str) and src.startswith("catlabel://artifacts/"):
                metadata = self.artifacts.get(src.rsplit("/", 1)[-1])
                embedded_bytes += (metadata["size_bytes"] + 2) // 3 * 4
                if embedded_bytes > MAX_REQUEST_BYTES:
                    raise ValueError("Portable export exceeds the document byte limit.")
                raw = self.artifacts.read_bytes(metadata["id"])
                element["src"] = "data:image/png;base64," + base64.b64encode(
                    raw
                ).decode("ascii")
            stack.extend(element.get("children", []))
        exported = {
            "catlabel_export_version": "1.0",
            "data": {
                "type": "project",
                "name": design["name"],
                "canvas_state": document,
            },
        }
        if len(canonical_bytes(exported)) > MAX_REQUEST_BYTES:
            raise ValueError("Portable export exceeds the document byte limit.")
        return exported

    def catalog(self, kind: str) -> JsonObject:
        from .documents import CanvasDocument, EditOperation
        from .layout_engine import TEMPLATE_METADATA

        if kind == "schema":
            return {
                "document": CanvasDocument.model_json_schema(),
                "edit_operation": EditOperation.model_json_schema(),
            }
        if kind == "templates":
            return {"templates": TEMPLATE_METADATA}
        if kind == "fonts":
            return {
                "fonts": sorted(
                    p.name
                    for p in FONTS_DIRECTORY.glob("*")
                    if p.suffix.lower() in {".ttf", ".otf"}
                )
            }
        if kind == "models":
            return printers.get_supported_models()
        if kind == "presets":
            with Session(self.engine) as session:
                return {
                    "presets": [
                        p.model_dump() for p in session.exec(select(LabelPreset)).all()
                    ]
                }
        raise ValueError("Unknown catalog kind.")

    def document_from_preset(self, preset_id: int, dpi: float) -> JsonObject:
        with Session(self.engine) as session:
            preset = session.get(LabelPreset, preset_id)
            if preset is None:
                raise ValueError("Preset not found. List them in the presets catalog.")
            return create_document(
                preset.width_mm,
                preset.height_mm,
                dpi,
                is_rotated=preset.is_rotated,
                split_mode=preset.split_mode,
                border=preset.border,
            )

    async def import_asset(self, encoded: str, mime_type: str) -> JsonObject:
        from fastapi import UploadFile

        if len(encoded) > ((MAX_UPLOAD_BYTES + 2) // 3) * 4:
            raise ValueError("Asset exceeds upload limit.")
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError("Asset exceeds upload limit.")
        if mime_type == "application/pdf":
            file = UploadFile(io.BytesIO(data), filename="input.pdf")
            pages = await convert_uploaded_pdf(file)
            result: list[JsonObject] = []
            for page in pages:
                payload = base64.b64decode(page.split(",", 1)[-1], validate=True)
                result.append(
                    self.artifacts.put_bytes(
                        payload, mime_type="image/png", kind="asset"
                    )
                )
            return {"assets": result}
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds image limit.")
        images = decode_image_payloads([encoded])
        try:
            return {
                "assets": [
                    self.artifacts.put_bytes(
                        _png(images[0]), mime_type="image/png", kind="asset"
                    )
                ]
            }
        finally:
            for image in images:
                image.close()

    def renderer_identity(self) -> JsonObject:
        from importlib.metadata import version

        bundle = hashlib.sha256()
        for path in sorted(FRONTEND_DIRECTORY.rglob("*")):
            if path.is_file():
                bundle.update(str(path.relative_to(FRONTEND_DIRECTORY)).encode())
                bundle.update(path.read_bytes())
        return {
            "frontend_sha256": bundle.hexdigest(),
            "playwright": version("playwright"),
            "template_sha256": content_hash(self.catalog("templates")),
            "render_contract": RENDER_CONTRACT,
        }

    async def preview(
        self, design_id: int, expected_revision: int, pages: list[int] | None = None
    ) -> JsonObject:
        project = self.get_design(design_id)
        if project["revision"] != expected_revision:
            raise projects.ProjectServiceError(
                409,
                {
                    "message": "Project changed.",
                    "current_revision": project["revision"],
                },
            )
        document = normalize_document(project["canvas_state"])
        available = [p["pageIndex"] for p in document["pageLayouts"]]
        selected = available if pages is None else pages
        if (
            not selected
            or len(set(selected)) != len(selected)
            or any(p not in available for p in selected)
        ):
            raise ValueError("Select existing unique pages.")
        render_document = copy.deepcopy(document)
        # Show the label as it reads. _execute turns it for the print head, once.
        render_document["isRotated"] = False
        render_document["pageLayouts"] = [
            p for p in document["pageLayouts"] if p["pageIndex"] in selected
        ]
        render_document["items"] = [
            i for i in document["items"] if i["pageIndex"] in selected
        ]
        render_document["currentPage"] = selected[0]
        # Existing renderer orders pages numerically. Preserve/report that order.
        selected = sorted(selected)
        page_mapping = {original: index for index, original in enumerate(selected)}
        for layout in render_document["pageLayouts"]:
            layout["pageIndex"] = page_mapping[layout["pageIndex"]]
        for item in render_document["items"]:
            item["pageIndex"] = page_mapping[item["pageIndex"]]
        render_document["currentPage"] = 0
        stack = list(render_document["items"])
        while stack:
            item = stack.pop()
            src = item.get("src")
            if isinstance(src, str) and src.startswith("catlabel://artifacts/"):
                raw = self.artifacts.read_bytes(src.rsplit("/", 1)[-1])
                item["src"] = "data:image/png;base64," + base64.b64encode(raw).decode(
                    "ascii"
                )
            elif isinstance(src, str) and not src.startswith("data:"):
                raise ValueError(
                    "Import image bytes as a managed asset before rendering."
                )
            stack.extend(item.get("children", []))
        validate_render_budget(
            render_document, records=len(document["batchRecords"]), copies=1
        )
        images = await render_via_browser_async(
            render_document, document["batchRecords"], 1
        )

        def store_pages() -> list[JsonObject]:
            try:
                return self.artifacts.put_many(
                    [_png(image) for image in images],
                    mime_type="image/png",
                    kind="preview_page",
                )
            finally:
                for image in images:
                    image.close()

        artifacts = await run_in_thread(store_pages)
        manifest = {
            "design_id": design_id,
            "revision": expected_revision,
            "document_hash": content_hash(document),
            "document": document,
            "pages": selected,
            "artifacts": artifacts,
            "dpi": document["dpi"],
            "width_mm": document["width"] * 25.4 / document["dpi"],
            "height_mm": document["height"] * 25.4 / document["dpi"],
            "renderer": self.renderer_identity(),
            "warnings": [],
        }
        metadata = self.artifacts.put_bytes(
            canonical_bytes(manifest), mime_type="application/json", kind="preview"
        )
        self.artifacts.pin(
            "preview:" + metadata["id"],
            [metadata["id"], *[a["id"] for a in artifacts]],
            expires_at=time.time() + 86400,
        )
        return {
            "preview_id": metadata["id"],
            "preview_hash": metadata["sha256"],
            **manifest,
        }

    def get_preview(self, preview_id: str) -> JsonObject:
        metadata = self.artifacts.get(preview_id)
        if metadata["kind"] != "preview" or metadata["expires_at"] < time.time():
            raise ValueError("Preview missing or expired.")
        return {
            "preview_id": preview_id,
            "preview_hash": metadata["sha256"],
            **json.loads(self.artifacts.read_bytes(preview_id)),
        }

    async def prepare(
        self,
        preview_id: str,
        expected_preview_hash: str,
        printer_address: str,
        copies: int | None = None,
    ) -> JsonObject:
        preview = self.get_preview(preview_id)
        if preview["preview_hash"] != expected_preview_hash:
            raise ValueError("Preview hash does not match.")
        if preview["renderer"]["render_contract"] != RENDER_CONTRACT:
            raise ValueError(
                "Another CatLabel version made this preview. Create a new preview."
            )
        device = await printers.find_printer(printer_address)
        profile = printers.get_printer_profile(device.address, db_engine=self.engine)
        target = printers.scan_result_payload(
            device, printers.identify_printer(device, profile.chosen_model)
        )
        if target["model_id"] == "generic":
            raise ValueError(
                "CatLabel does not know which model this printer is. Ask the user and "
                "set chosen_model with catlabel_printer_profile_update."
            )
        document = preview["document"]
        _require_printer_resolution(document, target)
        count = document["printCopies"] if copies is None else copies
        validate_render_budget(
            document, records=len(document["batchRecords"]), copies=count
        )
        with Session(self.engine) as session:
            settings = session.get(Settings, 1) or Settings()
        manifest = {
            "preview_id": preview_id,
            "preview_hash": expected_preview_hash,
            "printer_address": target["address"],
            "hardware": {
                "vendor": target["vendor"],
                "model_id": target["model_id"],
                "catalog_sha256": printers.hardware_catalog_hash(),
            },
            "settings": settings.model_dump(),
            "profile": profile.model_dump(),
            "copies": count,
            "split_mode": document["splitMode"],
            "dither": True,
            "is_rotated": document["isRotated"],
            "label_count": len(preview["artifacts"]) * count,
            "pages_per_record": len(preview["pages"]),
            "printer_transformations_resolved": False,
            "warnings": [
                *_fit_warnings(
                    document, target, profile.paper_preset, profile.paper_mode
                ),
                "The source PNGs are frozen. Vendor resizing, dithering, splitting and firmware may affect physical output.",
            ],
        }
        return self.jobs.create_plan(manifest, [a["id"] for a in preview["artifacts"]])

    def _load_page(self, artifact_id: str, is_rotated: bool) -> Image.Image:
        with Image.open(io.BytesIO(self.artifacts.read_bytes(artifact_id))) as stored:
            page = stored.convert("RGB")
        if not is_rotated:
            return page
        with page:
            return page.rotate(90, expand=True)

    async def _execute(
        self, manifest: JsonObject, on_delivery_start: Callable[[], Awaitable[None]]
    ) -> JsonObject:
        def load_labels() -> list[Image.Image]:
            sources = manifest["source_artifacts"]
            pages_per_record = manifest["pages_per_record"]
            images: list[Image.Image] = []
            try:
                for start in range(0, len(sources), pages_per_record):
                    first_copy = len(images)
                    for source in sources[start : start + pages_per_record]:
                        images.append(
                            self._load_page(source["id"], manifest["is_rotated"])
                        )
                    record = images[first_copy:]
                    for _ in range(manifest["copies"] - 1):
                        images.extend(page.copy() for page in record)
                return images
            except BaseException:
                for image in images:
                    image.close()
                raise

        return await execute_owned_print_jobs(
            manifest["printer_address"],
            lambda: decode_owned(load_labels),
            manifest["split_mode"],
            manifest["dither"],
            db_engine=self.engine,
            frozen_settings=manifest["settings"],
            frozen_profile=manifest["profile"],
            expected_hardware=manifest["hardware"],
            on_delivery_start=on_delivery_start,
        )
