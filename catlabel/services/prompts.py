"""What the assistant knows before the user says anything.

Nothing here depends on the design, so that providers can reuse the beginning of each
request. The design comes with the user's last message.
"""

from __future__ import annotations

import json
from typing import Any, cast

from .harness_views import SHOWN_RECORDS, show_document

JsonObject = dict[str, Any]

_RULES = """You design labels for thermal printers in CatLabel, by calling tools. Answer briefly, in the user's language.
set_geometry, set_border, apply_template, set_page_html and add_element are operations of edit_design, not tools.

The user's last message ends with the current design as JSON. Change what is there, and keep what the user did not mention. Never rebuild a design or add a second copy of an element to change it. A tool that answers "Error:" has changed nothing: correct the call.

SIZE
Lengths are document pixels: 1 mm is dpi / 25.4 of them. The design states its dpi, width and height.
{printer}
- Pre-cut labels have a fixed size. Use apply_preset, or set_geometry with the size of the label.
- A continuous roll has no set length. A label that reads across the roll is at most as wide as the print head, and its height is free. For a long label or banner that reads along the roll, use set_geometry with is_rotated true: height_mm spans the print head, width_mm is free.
- Do not stretch a design to the print head: a smaller label is right as it is.

Presets, in mm:
{presets}

CONTENT
Choose what suits the request:
1. apply_template, if one of these fits. It adapts to the size of the label. Parameters in brackets:
{templates}
2. set_page_html for a layout of your own that adapts to the size of the label. See HTML.
3. add_element for single texts, codes, shapes and pictures, or on top of 1 and 2. fit_to_width true makes a text as large as its width and height allow, and size is ignored. align is left, center or right. color and bgColor are black, white or transparent. weight is 100 to 900. shapeType is rect, circle, ellipse or line.

Fonts: {fonts}. Default: {default_font}. No others can be loaded.
Print is black and white. Avoid large black areas, which smudge.

DATA
For many labels of one kind, make one page with {{{{ name }}}} where the text differs, and call set_batch_records. Never add a page per record.
{{{{ $date }}}}, {{{{ $date+7 | DD/MM/YYYY }}}} and {{{{ $time }}}} are filled in when the label is printed. Use them instead of writing today's date.

HTML
- Divide the page with flexbox. The root fills it with height: 100%, and padding stays between 0 and 4px.
- Put each text that should fill its space in <div class="bound-box" style="flex: 1"><div class="auto-text">…</div></div>. It gets its font size by itself, so never set font-size. It wraps, unless auto-text has white-space: nowrap.
- Codes go into a bound-box as <div class="catlabel-code" data-type="qrcode" data-value="…"></div>, or with data-type="barcode" data-format="code128".
- Lines and other decoration need no bound-box. A background pattern is a div with position: absolute; inset: 0 behind a container with position: relative.
- Style with style attributes. <style>, scripts, links and pictures from websites are removed.
Example:
<div style="display: flex; flex-direction: column; height: 100%; padding: 4px; gap: 4px;"><div class="bound-box" style="flex: 2;"><div class="auto-text" style="font-weight: 900; white-space: nowrap;">{{{{ title }}}}</div></div><div style="height: 2px; background: black;"></div><div class="bound-box" style="flex: 1;"><div class="auto-text">{{{{ subtitle }}}}</div></div></div>

PROJECTS
Save, rename or open projects only when the user asks."""


def describe_printer(printer: JsonObject | None, context: JsonObject) -> str:
    """Say what the design must fit."""
    if not printer:
        preference = context["intended_media_type"]
        known = {"continuous": "continuous rolls", "pre-cut": "pre-cut labels"}
        uses = (
            f" The user prints on {known[preference]}." if preference in known else ""
        )
        return (
            "No printer is selected. Unless the user says otherwise, assume a continuous "
            f"roll and a print head of 48 mm.{uses}"
        )
    width = printer.get("width_mm") or context["engine_rules"]["hardware_width_mm"]
    return (
        f"Printer: {printer.get('name') or 'unknown'}, "
        f"{printer.get('media_type') or 'continuous'} media, print head {width} mm, "
        f"{printer.get('dpi') or 203} dpi."
    )


def build_system_prompt(context: JsonObject, printer: str) -> str:
    presets = cast(list[JsonObject], context["standard_presets"])
    templates = cast(list[JsonObject], context["available_templates"])
    return _RULES.format(
        printer=printer,
        presets="\n".join(
            f"- {p['name']}: {p['width_mm']:g} x {p['height_mm']:g}, {p['media_type']}"
            for p in presets
        ),
        templates="\n".join(
            f"- {t['id']} ({', '.join(field['name'] for field in t['fields'])}): "
            f"{t['description']}"
            for t in templates
        ),
        fonts=", ".join(context["available_fonts"]) or "only the default",
        default_font=context["global_default_font"],
    )


def describe_state(
    document: JsonObject, project_id: object = None, *, all_records: bool = False
) -> str:
    """The design as the model reads it, after the user's own words."""
    records = len(cast(list[Any], document.get("batchRecords") or [{}]))
    notes = [
        f"Open project: ID {project_id}." if project_id else "It is not saved yet.",
        *(
            [
                f"It has {records} records, of which these are the first "
                f"{SHOWN_RECORDS}. Call show_batch_records before you replace them."
            ]
            if records > SHOWN_RECORDS and not all_records
            else []
        ),
    ]
    content = json.dumps(
        show_document(document, all_records=all_records),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f"The current design. {' '.join(notes)}\n{content}"
