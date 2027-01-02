"""What the built-in assistant can do. Its edits are those of a harness."""

from __future__ import annotations

import inspect
import itertools
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, cast, get_type_hints

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model
from sqlmodel import Session, select

from ..core import database
from ..core.models import LabelPreset
from ..core.resource_limits import (
    MAX_BATCH_RECORDS,
    MAX_DIMENSION,
    batch_record_count,
)
from . import projects
from .documents import (
    ELEMENT_GUIDE,
    EditOperation,
    apply_operations,
    canonical_bytes,
    normalize_document,
)
from .embedded_data import restore_pictures
from .harness_views import describe_change
from .prompts import describe_state
from .schemas import compact_schema, explain_validation, inline_definitions

JsonObject = dict[str, Any]
ToolFunction = Callable[..., str]

# The editor sends these along with the design, and learns from them what happened.
_ACTIONS = "__actions__"
_PROJECT_ID = "__project_id__"
_REVISION = "__project_revision__"

PREVIEW_TOOL = "request_visual_preview"
RECORDS_TOOL = "show_batch_records"
_MOST_RECORDS_TO_READ = 500


@dataclass(frozen=True)
class AssistantTool:
    run: ToolFunction
    arguments: type[BaseModel]
    schema: JsonObject


TOOLS: dict[str, AssistantTool] = {}


def _tool(function: ToolFunction) -> ToolFunction:
    """Offer a function to the model, described by its docstring and parameters."""
    hints = get_type_hints(function, include_extras=True)
    fields: dict[str, Any] = {
        name: (
            hints[name],
            ... if parameter.default is parameter.empty else parameter.default,
        )
        for name, parameter in inspect.signature(function).parameters.items()
        if name != "canvas"
    }
    arguments = create_model(
        function.__name__,
        __config__=ConfigDict(extra="forbid", strict=True),
        **fields,
    )
    parameters = compact_schema(inline_definitions(arguments.model_json_schema()))
    parameters.pop("additionalProperties")
    TOOLS[function.__name__] = AssistantTool(
        function,
        arguments,
        {
            "type": "function",
            "function": {
                "name": function.__name__,
                "description": inspect.getdoc(function),
                "parameters": parameters,
            },
        },
    )
    return function


def tool_schemas(*, can_see: bool) -> list[JsonObject]:
    """Describe the tools. A preview only helps a model that can see it."""
    return [
        tool.schema for name, tool in TOOLS.items() if can_see or name != PREVIEW_TOOL
    ]


def design_of(canvas: JsonObject) -> JsonObject:
    """The design alone, without what the editor and the tools tell each other."""
    return {
        key: value
        for key, value in canvas.items()
        if key not in {_ACTIONS, _PROJECT_ID, _REVISION}
    }


def _report(canvas: JsonObject, action: JsonObject) -> None:
    canvas.setdefault(_ACTIONS, []).append(action)


def _text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _page(document: JsonObject, index: int) -> bytes:
    return canonical_bytes(
        [
            [page for page in document["pageLayouts"] if page["pageIndex"] == index],
            [item for item in document["items"] if item["pageIndex"] == index],
        ]
    )


def _edit(canvas: JsonObject, operations: list[JsonObject]) -> JsonObject:
    """Apply all operations or none, and turn the editor to a page that changed."""
    before = normalize_document(design_of(canvas))
    warnings: list[str] = []
    after = apply_operations(
        before, restore_pictures(operations, before), warnings=warnings
    )
    pages = sorted(page["pageIndex"] for page in after["pageLayouts"])
    changed = [page for page in pages if _page(before, page) != _page(after, page)]
    if changed and after["currentPage"] not in changed:
        after["currentPage"] = changed[0]
    for key in design_of(canvas):
        del canvas[key]
    canvas.update(after)
    described = describe_change(before, after)
    return {**described, "warnings": warnings} if warnings else described


@_tool
def edit_design(
    canvas: JsonObject,
    operations: Annotated[list[EditOperation], Field(min_length=1, max_length=100)],
) -> str:
    edits = [operation.model_dump(exclude_none=True) for operation in operations]
    return _text(_edit(canvas, edits))


TOOLS["edit_design"].schema["function"]["description"] = (
    "Change the design, all operations together or none. Use the ids that the design "
    f"shows to update or remove its elements.\n{ELEMENT_GUIDE}"
)


@_tool
def apply_preset(canvas: JsonObject, preset_name: str) -> str:
    """Give the label the size, orientation and border of a listed preset."""
    wanted = preset_name.strip().casefold()
    if not wanted:
        raise ValueError("Give the name of a preset.")
    with Session(database.engine) as session:
        presets = session.exec(select(LabelPreset)).all()
    found = [p for p in presets if p.name.casefold() == wanted] or [
        p for p in presets if wanted in p.name.casefold()
    ]
    if not found:
        raise ValueError(f"No preset is called {preset_name}.")
    if len(found) > 1:
        names = ", ".join(preset.name for preset in found)
        raise ValueError(f"Several presets match. Choose one of {names}.")
    preset = found[0]
    result = _edit(
        canvas,
        [
            {
                "op": "set_geometry",
                "width_mm": preset.width_mm,
                "height_mm": preset.height_mm,
                "is_rotated": preset.is_rotated,
                "split_mode": preset.split_mode,
            },
            {"op": "set_border", "border": preset.border},
        ],
    )
    return _text({"preset": preset.name, **result})


class Sequence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    variable_name: str = Field(min_length=1)
    start: int
    end: int
    prefix: str = ""
    suffix: str = ""
    padding: int = Field(
        default=0, ge=0, le=MAX_DIMENSION, description="Digits, filled with zeros."
    )


@_tool
def set_batch_records(
    canvas: JsonObject,
    variables_list: Annotated[
        list[JsonObject] | None,
        Field(description='One record per label: [{"name":"Alice"},{"name":"Bob"}].'),
    ] = None,
    variables_matrix: Annotated[
        JsonObject | None,
        Field(
            description='Every combination: {"size":["M2","M3"],"length":["5","10"]}.'
        ),
    ] = None,
    variables_sequence: Annotated[
        Sequence | None, Field(description="Serial numbers.")
    ] = None,
) -> str:
    """Print one label per record, each filling in the {{ variables }} of the design.

    Replaces all records. Several ways can be given together."""
    records = list(variables_list or [])
    sequence = variables_sequence
    numbers = abs(sequence.end - sequence.start) + 1 if sequence else 0
    axes = {
        name: cast(list[Any], values) if isinstance(values, list) else [values]
        for name, values in (variables_matrix or {}).items()
    }
    combinations = batch_record_count([], axes) if axes else 0
    total = len(records) + numbers + combinations
    if not total:
        raise ValueError(
            "Give variables_list, variables_matrix or variables_sequence. "
            "One empty record, [{}], prints a single label."
        )
    if total > MAX_BATCH_RECORDS:
        raise ValueError(f"Combined batch exceeds {MAX_BATCH_RECORDS} records.")
    if sequence:
        step = 1 if sequence.start <= sequence.end else -1
        records.extend(
            {
                sequence.variable_name: sequence.prefix
                + str(value).zfill(sequence.padding)
                + sequence.suffix
            }
            for value in range(sequence.start, sequence.end + step, step)
        )
    if axes:
        records.extend(
            dict(zip(axes, values, strict=True))
            for values in itertools.product(*axes.values())
        )
    _edit(canvas, [{"op": "set_batch", "records": records}])
    return f"Configured {len(records)} batch records."


@_tool
def show_batch_records(canvas: JsonObject) -> str:
    """Show all records. The design shows only the first 20, and whoever changes one
    record has to send all of them."""
    records = cast(list[JsonObject], canvas.get("batchRecords") or [{}])
    if len(records) > _MOST_RECORDS_TO_READ:
        raise ValueError(
            f"These are {len(records)} records, too many to rewrite here. Leave them "
            "as they are, and tell the user to change them under Data."
        )
    return _text(records)


@_tool
def clear_canvas(canvas: JsonObject) -> str:
    """Start a new, empty design of the same size. The open project stays as it was saved."""
    canvas.update(
        items=[],
        currentPage=0,
        pageLayouts=[{"pageIndex": 0, "htmlContent": "", "activeTemplate": None}],
    )
    canvas.pop(_PROJECT_ID, None)
    canvas.pop(_REVISION, None)
    _report(canvas, {"action": "detached_project"})
    return "The design is empty and belongs to no project."


@_tool
def request_visual_preview(canvas: JsonObject) -> str:
    """See the current page as it will print. Use it to check a complex layout."""
    _report(canvas, {"action": "frontend_visual_preview"})
    return "The picture comes with the next message."


@_tool
def list_directory(canvas: JsonObject, category_id: int | None = None) -> str:
    """List the folders and projects inside a folder. Without an id, those outside any."""
    return _text(projects.list_directory(category_id, db_engine=database.engine))


@_tool
def create_category(canvas: JsonObject, name: str, parent_id: int | None = None) -> str:
    """Create a folder for projects."""
    category = projects.create_category(
        projects.CategoryCreate(name=name, parent_id=parent_id),
        db_engine=database.engine,
    )
    _report(canvas, {"action": "refresh_projects"})
    return f"Folder '{category.name}' created with ID {category.id}."


@_tool
def load_project(canvas: JsonObject, project_id: int) -> str:
    """Open a saved project in place of the current design, and read it."""
    project = projects.get_project(project_id, db_engine=database.engine)
    document = cast(JsonObject, json.loads(project.canvas_state_json))
    actions = canvas.get(_ACTIONS, [])
    canvas.clear()
    canvas.update(
        document,
        **{_ACTIONS: actions, _PROJECT_ID: project.id, _REVISION: project.revision},
    )
    _report_project(canvas, "loaded_project_id", project.name)
    return f"Opened '{project.name}'. {describe_state(document, project.id)}"


def _report_project(canvas: JsonObject, action: str, name: str) -> None:
    _report(
        canvas,
        {
            "action": action,
            "name": name,
            "project_id": canvas[_PROJECT_ID],
            "revision": canvas[_REVISION],
        },
    )


@_tool
def save_project(canvas: JsonObject, name: str, category_id: int | None = None) -> str:
    """Save the current design as a new project, in a folder if its id is given."""
    project = projects.create_project(
        projects.ProjectCreate(
            name=name, category_id=category_id, canvas_state=design_of(canvas)
        ),
        db_engine=database.engine,
    )
    canvas[_PROJECT_ID] = project.id
    canvas[_REVISION] = project.revision
    _report_project(canvas, "saved_project_id", project.name)
    _report(canvas, {"action": "refresh_projects"})
    return f"Project '{project.name}' saved with ID {project.id}."


@_tool
def update_project(canvas: JsonObject, project_id: int, name: str | None = None) -> str:
    """Save the current design over the open project, and rename it if a name is given."""
    revision = canvas.get(_REVISION)
    if (
        project_id <= 0
        or project_id != canvas.get(_PROJECT_ID)
        or type(revision) is not int
        or revision <= 0
    ):
        raise ValueError("Load the target saved project before updating it.")
    changes: JsonObject = {} if name is None else {"name": name}
    try:
        project = projects.update_project(
            project_id,
            projects.ProjectUpdate(
                **changes, expected_revision=revision, canvas_state=design_of(canvas)
            ),
            db_engine=database.engine,
        )
    except projects.ProjectServiceError as error:
        if error.status_code in (409, 428):
            raise ValueError(
                "The project changed or its revision could not be verified. "
                "Reload it and review the latest contents before updating."
            ) from error
        raise
    canvas[_REVISION] = project.revision
    _report_project(canvas, "saved_project_id", project.name)
    _report(canvas, {"action": "refresh_projects"})
    return f"Project '{project.name}' (ID {project.id}) updated."


def _ask_to_delete(
    canvas: JsonObject, kind: Literal["project", "folder"], target_id: int, name: str
) -> str:
    action = {
        "action": "deletion_review_required",
        "target_kind": kind,
        "target_id": target_id,
        "name": name,
    }
    if action not in canvas.get(_ACTIONS, []):
        _report(canvas, action)
    return (
        f"Confirmation required: Open Projects, find {kind} '{name}' (ID {target_id}), "
        "and choose Actions > Delete to review and confirm deletion. "
        "The assistant has not deleted any saved content."
    )


@_tool
def delete_project(canvas: JsonObject, project_id: int) -> str:
    """Ask the user to delete a project. Only the user can, under Projects > Actions."""
    project = projects.get_project(project_id, db_engine=database.engine)
    return _ask_to_delete(canvas, "project", project_id, project.name)


@_tool
def delete_category(canvas: JsonObject, category_id: int) -> str:
    """Ask the user to delete a folder and all that is in it. Only the user can."""
    category = projects.get_category(category_id, db_engine=database.engine)
    return _ask_to_delete(canvas, "folder", category_id, category.name)


@_tool
def trigger_ui_action(canvas: JsonObject, action: Literal["print"]) -> str:
    """Ask the user to check the labels and print them. Nothing is sent to the printer."""
    _report(canvas, {"action": f"{action}_review_required"})
    return (
        "Confirmation required: Review the labels, copies and printer, then use Print "
        "in the app. The assistant has not sent a print job."
    )


def execute_tool(name: str, args: JsonObject, canvas: JsonObject) -> str:
    """Run a tool on the design. A refusal says why and changes nothing."""
    tool = TOOLS.get(name)
    if tool is None:
        return f"Error: There is no tool called {name}."
    before = _text(design_of(canvas))
    try:
        values = tool.arguments.model_validate(args)
        given = {field: getattr(values, field) for field in values.model_fields_set}
        result = tool.run(canvas, **given)
    except ValidationError as error:
        return f"Error: {explain_validation(error)}"
    except (ValueError, HTTPException, projects.ProjectServiceError) as error:
        return f"Error: {getattr(error, 'detail', error)}"
    if name != "load_project" and before != _text(design_of(canvas)):
        # The editor shows a design as unsaved if it changed after opening or saving.
        for action in canvas.get(_ACTIONS, []):
            if action["action"] in {"loaded_project_id", "saved_project_id"}:
                action["edited"] = True
    return result
