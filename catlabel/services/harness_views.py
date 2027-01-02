"""What a model is told: enough for the next step, without what it cannot use."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

from .embedded_data import name_pictures

JsonObject = dict[str, Any]

SHOWN_RECORDS = 20


def _time(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def _given(value: JsonObject) -> JsonObject:
    return {key: part for key, part in value.items() if part not in (None, {}, [])}


def describe_document(document: JsonObject) -> JsonObject:
    """A document without its content."""
    dpi = document.get("dpi") or document.get("__dpi__") or 203
    return {
        "width": document.get("width"),
        "height": document.get("height"),
        "width_mm": round(document.get("width", 0) * 25.4 / dpi, 1),
        "height_mm": round(document.get("height", 0) * 25.4 / dpi, 1),
        "dpi": dpi,
        "is_rotated": bool(document.get("isRotated")),
        "pages": len(document.get("pageLayouts") or [None]),
        "elements": len(document.get("items") or []),
        "records": len(document.get("batchRecords") or [{}]),
    }


def describe_design(design: JsonObject) -> JsonObject:
    """A saved design without its content."""
    keys = ("id", "name", "category_id", "revision")
    return {
        **{key: design[key] for key in keys},
        **describe_document(design["canvas_state"]),
    }


def describe_change(before: JsonObject, after: JsonObject) -> JsonObject:
    """A document that was just changed, with the ids that it did not have."""

    def found(document: JsonObject, kind: str, key: str) -> list[Any]:
        entries = cast(list[JsonObject], document.get(kind) or [])
        return [entry[key] for entry in entries if key in entry]

    old_ids = set(found(before, "items", "id"))
    old_pages = found(before, "pageLayouts", "pageIndex")
    return {
        **describe_document(after),
        "added_elements": [i for i in found(after, "items", "id") if i not in old_ids],
        "added_pages": [
            page
            for page in found(after, "pageLayouts", "pageIndex")
            if page not in old_pages
        ],
    }


def describe_edit(before: JsonObject, after: JsonObject) -> JsonObject:
    """A saved design that was just changed."""
    return {
        **describe_design(after),
        **describe_change(before["canvas_state"], after["canvas_state"]),
    }


def show_document(document: JsonObject, *, all_records: bool = False) -> JsonObject:
    """A document's content. Pictures are named, and long batches cut short."""
    document = dict(document)
    document["pageLayouts"] = [
        # A template is drawn from its values, never from the HTML saved with it.
        {key: value for key, value in page.items() if key != "htmlContent"}
        if cast(JsonObject, page.get("activeTemplate") or {}).get("id")
        else page
        for page in document.get("pageLayouts") or []
    ]
    if not all_records:
        records = document.get("batchRecords") or [{}]
        document["batchRecords"] = records[:SHOWN_RECORDS]
    return cast(JsonObject, name_pictures(document))


def show_design(design: JsonObject, *, all_records: bool = False) -> JsonObject:
    """A saved design with its content."""
    document = cast(JsonObject, design["canvas_state"])
    return {
        **{key: design[key] for key in ("id", "name", "category_id", "revision")},
        "records": len(document.get("batchRecords") or [{}]),
        "canvas_state": show_document(document, all_records=all_records),
    }


def describe_preview(preview: JsonObject, image_index: int) -> JsonObject:
    artifacts = cast(list[JsonObject], preview["artifacts"])
    if not 0 <= image_index < len(artifacts):
        raise ValueError(f"image_index must be between 0 and {len(artifacts) - 1}.")
    return {
        "preview_id": preview["preview_id"],
        "preview_hash": preview["preview_hash"],
        "design_id": preview["design_id"],
        "revision": preview["revision"],
        "pages": preview["pages"],
        "label_count": len(artifacts),
        "width_mm": round(preview["width_mm"], 1),
        "height_mm": round(preview["height_mm"], 1),
        "dpi": preview["dpi"],
        "image_index": image_index,
        "artifact_id": artifacts[image_index]["id"],
        **_given({"warnings": preview["warnings"]}),
    }


def describe_plan(plan: JsonObject) -> JsonObject:
    manifest = cast(JsonObject, plan["manifest"])
    profile = cast(JsonObject, manifest["profile"])
    names = ("speed", "energy", "feed_lines", "paper_mode", "paper_preset")
    settings = _given({name: profile.get(name) for name in names})
    if manifest["hardware"]["vendor"] == "generic":
        # These drivers take the general settings where the printer has none of its own.
        general = cast(JsonObject, manifest["settings"])
        if not settings.get("speed") and general["speed"] > 0:
            settings["speed"] = general["speed"]
        settings.setdefault("feed_lines", general["feed_lines"])
    return {
        "plan_id": plan["id"],
        "plan_hash": plan["plan_hash"],
        "expires_at": _time(plan["expires_at"]),
        "preview_id": manifest["preview_id"],
        "printer_address": manifest["printer_address"],
        "model": f"{manifest['hardware']['vendor']}:{manifest['hardware']['model_id']}",
        "label_count": manifest["label_count"],
        "copies": manifest["copies"],
        "is_rotated": manifest["is_rotated"],
        "split_mode": manifest["split_mode"],
        "printer_settings": settings,
        "warnings": manifest["warnings"],
    }


def describe_job(job: JsonObject) -> JsonObject:
    times = ("created_at", "sending_at", "completed_at")
    hidden = {"plan_hash", "forensic", "updated_at", "accepted_at", "attempt", *times}
    return _given(
        {
            **{key: value for key, value in job.items() if key not in hidden},
            **{key: _time(job[key]) for key in times},
        }
    )


def list_job(job: JsonObject) -> JsonObject:
    keys = (
        "id",
        "state",
        "design_id",
        "design_name",
        "printer_address",
        "label_count",
    )
    error = cast(JsonObject, job["error"] or {})
    return _given(
        {
            **{key: job.get(key) for key in keys},
            "created_at": _time(job["created_at"]),
            "error": error.get("code"),
        }
    )
