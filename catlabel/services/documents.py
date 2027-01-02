"""Canonical canvas documents and atomic, harness-independent editing."""

from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid
from collections.abc import Iterable
from typing import Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core.resource_limits import (
    MAX_CANVAS_ENTRIES,
    MAX_DIMENSION,
    MAX_PRINT_COPIES,
)
from .layout_engine import TEMPLATE_METADATA

JsonObject = dict[str, Any]
Percent = Annotated[str, Field(pattern=r"^-?\d+(?:\.\d+)?%$")]
Border = Literal["none", "box", "top", "bottom", "cut_line"]
ElementKind = Literal[
    "text",
    "icon_text",
    "image",
    "html",
    "barcode",
    "qrcode",
    "shape",
    "cut_line_indicator",
    "group",
    "label_template",
]

# What the renderer reads. Other fields are kept, but have no effect.
COMMON_FIELDS = (
    "id",
    "type",
    "pageIndex",
    "x",
    "y",
    "width",
    "height",
    "rotation",
    "border_style",
    "border_thickness",
)
ELEMENT_FIELDS: dict[str, tuple[str, ...]] = {
    "text": (
        "text",
        "font",
        "size",
        "weight",
        "italic",
        "underline",
        "align",
        "verticalAlign",
        "lineHeight",
        "padding",
        "no_wrap",
        "fit_to_width",
        "batch_scale_mode",
        "invert",
        "bg_white",
        "color",
        "bgColor",
    ),
    "image": ("src", "name"),
    "qrcode": ("data", "text"),
    "barcode": ("data", "text", "barcode_type"),
    "shape": ("shapeType", "fill", "stroke", "strokeWidth"),
    "html": ("html", "font"),
    "group": ("children",),
    "icon_text": (
        "text",
        "font",
        "size",
        "weight",
        "align",
        "text_x",
        "text_y",
        "icon_src",
        "icon_size",
        "icon_x",
        "icon_y",
        "fit_to_width",
        "no_wrap",
    ),
    "cut_line_indicator": ("isVertical",),
}
BARCODE_TYPES = ("code128", "code39", "ean13")
ELEMENT_GUIDE = (
    "Every element takes x, y, width, height and rotation in document pixels, "
    "pageIndex, border_style and border_thickness. Besides:\n"
    + "\n".join(
        f"- {kind}: {', '.join(ELEMENT_FIELDS[kind])}"
        for kind in ("text", "image", "qrcode", "barcode", "shape", "html", "group")
    )
)


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def content_hash(value: object) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


class CanvasElement(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    id: str = Field(min_length=1, max_length=128)
    type: ElementKind
    pageIndex: int = Field(default=0, ge=0, lt=500)
    x: float | Percent = 0.0
    y: float | Percent = 0.0
    width: float | Percent | None = None
    height: float | Percent | None = None
    rotation: float = 0.0
    text: str | None = None
    data: str | None = None
    src: str | None = None
    html: str | None = None
    font: str | None = None
    size: float | None = Field(default=None, gt=0)
    barcode_type: Literal["code128", "code39", "ean13"] | None = None
    shapeType: Literal["rect", "circle", "ellipse", "line"] | None = None
    children: list[CanvasElement] | None = None

    @field_validator("x", "y", "width", "height")
    @classmethod
    def geometry(cls, value: float | str | None) -> float | str | None:
        if isinstance(value, str) and not re.fullmatch(r"-?\d+(?:\.\d+)?%", value):
            raise ValueError("Geometry strings must be percentages.")
        return value

    @model_validator(mode="after")
    def group_children(self) -> CanvasElement:
        if self.type == "group" and self.children is None:
            raise ValueError("Groups require children.")
        return self


class PageLayout(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    pageIndex: int = Field(ge=0, lt=500)
    htmlContent: str = ""
    activeTemplate: JsonObject | None = None


class CanvasDocument(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    document_version: Literal[1] = 1
    dpi: float = Field(default=203, gt=0, le=2400)
    width: float = Field(default=384, gt=0, le=MAX_DIMENSION)
    height: float = Field(default=384, gt=0, le=MAX_DIMENSION)
    canvasBorder: Border = "none"
    canvasBorderThickness: float = Field(default=4, gt=0, le=MAX_DIMENSION)
    isRotated: bool = False
    splitMode: bool = False
    pageLayouts: list[PageLayout] = Field(
        default_factory=lambda: [PageLayout(pageIndex=0)], min_length=1, max_length=500
    )
    items: list[CanvasElement] = Field(
        default_factory=list, max_length=MAX_CANVAS_ENTRIES
    )
    currentPage: int = Field(default=0, ge=0, lt=500)
    batchRecords: list[JsonObject] = Field(
        default_factory=lambda: [{}], min_length=1, max_length=1000
    )
    printCopies: int = Field(default=1, ge=1, le=MAX_PRINT_COPIES)


def normalize_document(value: JsonObject) -> JsonObject:
    """Migrate known legacy shapes once, preserve extras, validate all geometry."""
    document = copy.deepcopy(value)
    if "dpi" not in document:
        document["dpi"] = document.pop("__dpi__", 203)
    layouts = document.get("pageLayouts")
    if not layouts:
        document["pageLayouts"] = [
            {
                "pageIndex": 0,
                "htmlContent": document.pop("htmlContent", ""),
                "activeTemplate": document.pop("activeTemplate", None),
            }
        ]
    pending: list[tuple[object, int, object]] = [(document.get("items", []), 0, None)]
    ids: set[str] = set()
    count = 0
    while pending:
        elements, depth, page = pending.pop()
        if not isinstance(elements, list) or depth > 32:
            raise ValueError("Invalid elements or group depth exceeds 32.")
        for raw_element in cast(list[object], elements):
            count += 1
            if count > MAX_CANVAS_ENTRIES or not isinstance(raw_element, dict):
                raise ValueError("Element limit exceeded or invalid element.")
            element = cast(JsonObject, raw_element)
            if "id" not in element:
                element["id"] = f"legacy-{count}"
            element["id"] = str(element["id"])
            if element["id"] in ids:
                if depth == 0:
                    raise ValueError("Element IDs must be unique.")
                # Editors up to 0.3.2 copied a group without renaming its elements.
                element["id"] = uuid.uuid4().hex
            ids.add(element["id"])
            if depth:
                element["pageIndex"] = page
            if "barcodeType" in element:  # The schema up to 0.3.2 called it this.
                element.setdefault("barcode_type", element.pop("barcodeType"))
            if element.get("barcode_type") not in (None, *BARCODE_TYPES):
                element["barcode_type"] = "code128"  # As they have always been drawn.
            if "children" in element:
                children = element["children"]
                pending.append((children, depth + 1, element.get("pageIndex", 0)))
    normalized = CanvasDocument.model_validate(document).model_dump(exclude_none=True)
    pages = {page["pageIndex"] for page in normalized["pageLayouts"]}
    if len(pages) != len(normalized["pageLayouts"]):
        raise ValueError("Page indices must be unique.")
    if normalized["currentPage"] not in pages:
        raise ValueError("Current page must exist.")
    for item in normalized["items"]:
        if item["pageIndex"] not in pages:
            raise ValueError("Element page must exist.")
    canonical_bytes(normalized)  # Reject NaN/Infinity, including preserved fields.
    return normalized


def create_document(
    width_mm: float,
    height_mm: float,
    dpi: float = 203,
    *,
    is_rotated: bool = False,
    split_mode: bool = False,
    border: str = "none",
) -> JsonObject:
    return normalize_document(
        {
            "dpi": dpi,
            "width": round(width_mm * dpi / 25.4),
            "height": round(height_mm * dpi / 25.4),
            "isRotated": is_rotated,
            "splitMode": split_mode,
            "canvasBorder": border,
        }
    )


# The same lengths as scaleItemForDpi in the editor. All are in document pixels.
_ELEMENT_LENGTHS = (
    "x",
    "y",
    "width",
    "height",
    "size",
    "padding",
    "border_thickness",
    "strokeWidth",
    "icon_size",
    "icon_x",
    "icon_y",
    "text_x",
    "text_y",
)


def _scale_element(element: JsonObject, scale: float) -> None:
    """Keep an element's printed size when the document's resolution changes."""
    if scale == 1:
        return
    # An element without a size is drawn in this many dots at any resolution.
    kind = element.get("type")
    if not element.get("width"):
        element["width"] = 100
    if kind == "text":
        # Its height follows from its text.
        element["size"] = element.get("size") or 12
    elif kind != "qrcode" and not element.get("height"):
        element["height"] = 1 if element.get("shapeType") == "line" else 50
    for key in _ELEMENT_LENGTHS:
        value = element.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            element[key] = value * scale
    for child in cast(list[JsonObject], element.get("children") or []):
        _scale_element(child, scale)


def check_element(
    element: JsonObject, known: Iterable[str] = (), *, warnings: list[str]
) -> None:
    """Refuse what would be drawn as something else, and name fields without effect."""
    kind = element.get("type")
    barcode = element.get("barcode_type", element.get("barcodeType"))
    if kind == "barcode" and barcode not in (None, *BARCODE_TYPES):
        raise ValueError(f"barcode_type must be one of {', '.join(BARCODE_TYPES)}.")
    fields = ELEMENT_FIELDS.get(str(kind))
    if fields is not None:
        expected = {*COMMON_FIELDS, *fields, *known, "barcodeType"}
        if unknown := sorted(element.keys() - expected):
            warnings.append(
                f"{kind} elements ignore {', '.join(unknown)}. Their own fields are "
                f"{', '.join(fields)}."
            )
    for child in cast(list[object], element.get("children") or []):
        if isinstance(child, dict):
            check_element(cast(JsonObject, child), warnings=warnings)


def _find_page(document: JsonObject, index: int) -> JsonObject:
    for page in cast(list[JsonObject], document["pageLayouts"]):
        if page["pageIndex"] == index:
            return page
    raise ValueError(
        f"Page {index} not found. Pages are counted from 0, and add_page adds the next."
    )


def _check_template(template_id: str, params: JsonObject) -> None:
    """Refuse values that the template would silently replace by its defaults."""
    template = next((t for t in TEMPLATE_METADATA if t["id"] == template_id), None)
    if template is None:
        known = ", ".join(t["id"] for t in TEMPLATE_METADATA)
        raise ValueError(f"Unknown template. Choose one of {known}.")
    fields: dict[str, JsonObject] = {
        field["name"]: field for field in template["fields"]
    }
    if unknown := sorted(params.keys() - fields.keys()):
        raise ValueError(
            f"{template_id} has no {', '.join(unknown)}. Its params are "
            f"{', '.join(fields)}."
        )
    for name, field in fields.items():
        value = params.get(name)
        if field.get("required") and not value:
            raise ValueError(f"{template_id} needs {name}.")
        if value is None or (isinstance(value, str) and "{{" in value):
            continue
        if field["type"] == "boolean" and not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false.")
        if field["type"] == "select":
            options = [option["value"] for option in field["options"]]
            if value not in options:
                raise ValueError(f"{name} must be one of {', '.join(options)}.")
        elif field["type"] != "boolean" and not isinstance(value, (str, int, float)):
            raise ValueError(f"{name} must be text.")


def apply_operations(
    value: JsonObject,
    operations: list[JsonObject],
    *,
    warnings: list[str] | None = None,
) -> JsonObject:
    """All edits commit together after complete validation; no mutations on error."""
    if not 1 <= len(operations) <= 100:
        raise ValueError("Supply 1 to 100 operations.")
    if warnings is None:
        warnings = []
    document = normalize_document(value)
    for operation in operations:
        op = operation.get("op")
        if op == "add_element":
            item = copy.deepcopy(operation["element"])
            check_element(item, warnings=warnings)
            _find_page(document, item.setdefault("pageIndex", 0))
            item.setdefault("id", uuid.uuid4().hex)
            document["items"].append(item)
        elif op in {"update_element", "remove_element"}:

            def edit(
                elements: list[JsonObject],
                operation: JsonObject = operation,
                op: str = op,
            ) -> bool:
                for index, element in enumerate(elements):
                    if element["id"] == operation["id"]:
                        if op == "remove_element":
                            elements.pop(index)
                        else:
                            patch = dict(operation["patch"])
                            if "barcodeType" in patch:  # Its name up to 0.3.2.
                                patch.setdefault(
                                    "barcode_type", patch.pop("barcodeType")
                                )
                            if "id" in patch and patch["id"] != element["id"]:
                                raise ValueError("Element identity cannot change.")
                            check_element(
                                {**element, **patch}, element, warnings=warnings
                            )
                            if "pageIndex" in patch:
                                _find_page(document, patch["pageIndex"])
                            element.update(copy.deepcopy(patch))
                        return True
                    if isinstance(element.get("children"), list) and edit(
                        element["children"]
                    ):
                        return True
                return False

            if not edit(document["items"]):
                raise ValueError(f"Element {operation['id']} not found.")
        elif op == "set_geometry":
            dpi = operation.get("dpi", document["dpi"])
            for item in document["items"]:
                _scale_element(item, dpi / document["dpi"])
            document.update(
                dpi=dpi,
                width=round(operation["width_mm"] * dpi / 25.4),
                height=round(operation["height_mm"] * dpi / 25.4),
                isRotated=operation.get("is_rotated", document["isRotated"]),
                splitMode=operation.get("split_mode", document["splitMode"]),
            )
        elif op == "set_border":
            document["canvasBorder"] = operation["border"]
            document["canvasBorderThickness"] = operation.get(
                "thickness", document["canvasBorderThickness"]
            )
        elif op == "set_batch":
            document["batchRecords"] = copy.deepcopy(operation["records"])
            document["printCopies"] = operation.get("copies", document["printCopies"])
        elif op in {"add_page", "duplicate_page"}:
            index = max(p["pageIndex"] for p in document["pageLayouts"]) + 1
            page = {"pageIndex": index, "htmlContent": "", "activeTemplate": None}
            if op == "duplicate_page":
                source = operation["page_index"]
                page = copy.deepcopy(_find_page(document, source))
                page["pageIndex"] = index
                for item in list(document["items"]):
                    if item["pageIndex"] == source:
                        cloned = copy.deepcopy(item)
                        stack = [cloned]
                        while stack:
                            node = stack.pop()
                            node.update(id=uuid.uuid4().hex, pageIndex=index)
                            stack.extend(node.get("children", []))
                        document["items"].append(cloned)
            document["pageLayouts"].append(page)
        elif op == "remove_page":
            index = operation["page_index"]
            _find_page(document, index)
            if len(document["pageLayouts"]) == 1:
                raise ValueError("A document must retain at least one page.")
            document["pageLayouts"] = [
                p for p in document["pageLayouts"] if p["pageIndex"] != index
            ]
            document["items"] = [
                i for i in document["items"] if i["pageIndex"] != index
            ]
            mapping = {
                old: new
                for new, old in enumerate(
                    sorted(p["pageIndex"] for p in document["pageLayouts"])
                )
            }
            for page in document["pageLayouts"]:
                page["pageIndex"] = mapping[page["pageIndex"]]
            for item in document["items"]:
                item["pageIndex"] = mapping[item["pageIndex"]]
            document["currentPage"] = 0
        elif op == "apply_template":
            template_id = operation["template_id"]
            params = copy.deepcopy(operation.get("params", {}))
            _check_template(template_id, params)
            page = _find_page(document, operation.get("page_index", 0))
            page["activeTemplate"] = {"id": template_id, "params": params}
            page["htmlContent"] = (
                ""  # React generates canonical markup from this metadata.
            )
        elif op == "set_page_html":
            page = _find_page(document, operation.get("page_index", 0))
            page.update(htmlContent=operation["html"], activeTemplate=None)
        else:
            raise ValueError(f"Unsupported edit operation: {op}")
    return normalize_document(document)


class EditOperation(BaseModel):
    """A supported atomic edit. Geometry is in document pixels except set_geometry's millimetres."""

    model_config = ConfigDict(extra="forbid", strict=True)
    op: Literal[
        "add_element",
        "update_element",
        "remove_element",
        "add_page",
        "duplicate_page",
        "remove_page",
        "set_geometry",
        "set_border",
        "apply_template",
        "set_page_html",
        "set_batch",
    ]
    element: JsonObject | None = Field(
        default=None,
        description="Required for add_element; type, geometry and content; id generated when omitted.",
    )
    id: str | None = Field(
        default=None, description="Existing element ID for update/remove."
    )
    patch: JsonObject | None = Field(
        default=None, description="Changed element fields for update_element."
    )
    width_mm: float | None = Field(default=None, gt=0)
    height_mm: float | None = Field(default=None, gt=0)
    dpi: float | None = Field(
        default=None,
        gt=0,
        le=2400,
        description="For set_geometry: the printer's dpi. Elements keep their size in millimetres. Unchanged when omitted.",
    )
    is_rotated: bool | None = Field(
        default=None,
        description="For set_geometry: true when the label reads along the roll, so that height_mm spans the print head. Unchanged when omitted.",
    )
    split_mode: bool | None = Field(
        default=None,
        description="For set_geometry: print a design wider than the print head as strips. Unchanged when omitted.",
    )
    border: Border | None = None
    thickness: float | None = Field(default=None, gt=0)
    records: list[JsonObject] | None = Field(
        default=None, min_length=1, max_length=1000
    )
    copies: int | None = Field(default=None, ge=1, le=MAX_PRINT_COPIES)
    page_index: int | None = Field(default=None, ge=0, lt=500)
    template_id: str | None = None
    params: JsonObject | None = None
    html: str | None = Field(
        default=None,
        description="For set_page_html: what the page shows under its elements. Replaces its HTML or template.",
    )

    @model_validator(mode="after")
    def required_arguments(self) -> EditOperation:
        required = {
            "add_element": ["element"],
            "update_element": ["id", "patch"],
            "remove_element": ["id"],
            "duplicate_page": ["page_index"],
            "remove_page": ["page_index"],
            "set_geometry": ["width_mm", "height_mm"],
            "set_border": ["border"],
            "apply_template": ["template_id"],
            "set_page_html": ["html"],
            "set_batch": ["records"],
        }
        for name in required.get(self.op, []):
            if getattr(self, name) is None:
                raise ValueError(f"{name} is required for {self.op}.")
        return self
