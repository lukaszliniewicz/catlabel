"""Lists of what CatLabel knows: short enough to read whole, with details on request."""

from __future__ import annotations

from typing import Any, Literal, cast

from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from ..core.models import LabelPreset
from ..core.paths import FONTS_DIRECTORY
from . import printers
from .documents import COMMON_FIELDS, ELEMENT_FIELDS, CanvasDocument
from .layout_engine import TEMPLATE_METADATA

JsonObject = dict[str, Any]
CatalogKind = Literal["schema", "fonts", "templates", "presets", "models"]


def _table(columns: tuple[str, ...], entries: list[JsonObject]) -> JsonObject:
    """Name each column once."""
    return {
        "columns": columns,
        "rows": [[entry.get(name) for name in columns] for entry in entries],
    }


def _matches(query: str | None, *texts: object) -> bool:
    text = " ".join(str(text) for text in texts if text).lower()
    return all(word in text for word in (query or "").lower().split())


def _models(query: str | None, entry_id: str | None) -> JsonObject:
    models = [
        {**model, "id": f"{model['vendor']}:{model['model_id']}"}
        for model in cast(list[JsonObject], printers.get_supported_models()["models"])
    ]
    if entry_id is not None:
        wanted = entry_id.lower()
        found = [
            m for m in models if wanted in (m["id"].lower(), m["model_id"].lower())
        ]
        if not found:
            raise ValueError("Model not found. Leave id out to list them.")
        return {"models": found}
    return _table(
        ("id", "name", "width_mm", "dpi", "media_type"),
        [m for m in models if _matches(query, m["id"], m["name"], m["media_type"])],
    )


def _templates(query: str | None, entry_id: str | None) -> JsonObject:
    if entry_id is not None:
        found = [t for t in TEMPLATE_METADATA if t["id"] == entry_id]
        if not found:
            raise ValueError("Template not found. Leave id out to list them.")
        return {"templates": found}
    return {
        "templates": [
            {
                "id": template["id"],
                "name": template["name"],
                "description": template["description"],
                "params": [field["name"] for field in template["fields"]],
            }
            for template in TEMPLATE_METADATA
            if _matches(query, template["name"], template["description"])
        ]
    }


def _presets(engine: Engine, query: str | None) -> JsonObject:
    with Session(engine) as session:
        presets = [p.model_dump() for p in session.exec(select(LabelPreset)).all()]
    return _table(
        ("id", "name", "width_mm", "height_mm", "is_rotated", "split_mode"),
        [p for p in presets if _matches(query, p["name"])],
    )


def read_catalog(
    engine: Engine,
    kind: CatalogKind,
    query: str | None = None,
    entry_id: str | None = None,
) -> JsonObject:
    if kind == "models":
        return _models(query, entry_id)
    if kind == "templates":
        return _templates(query, entry_id)
    if kind == "presets":
        return _presets(engine, query)
    if kind == "fonts":
        fonts = [
            path.name
            for path in FONTS_DIRECTORY.glob("*")
            if path.suffix.lower() in {".ttf", ".otf"} and _matches(query, path.name)
        ]
        return {"fonts": sorted(fonts)}
    return {
        "document": CanvasDocument.model_json_schema(),
        "element_fields": {"every element": COMMON_FIELDS, **ELEMENT_FIELDS},
    }
