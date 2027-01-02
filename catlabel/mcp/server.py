"""Official SDK tools/resources over shared CatLabel application services."""

from __future__ import annotations

import base64
import inspect
import json
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypeVar, cast

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceNotFoundError
from mcp.server.mcpserver.tools import Tool
from mcp.types import CallToolResult, ImageContent, ResourceLink, ToolAnnotations
from pydantic import BaseModel, Field

from .. import __version__
from ..services import printers, projects
from ..services.artifacts import ArtifactError
from ..services.catalog import CatalogKind, read_catalog
from ..services.documents import (
    ELEMENT_FIELDS,
    EditOperation,
    apply_operations,
    canonical_bytes,
    check_element,
    create_document,
    normalize_document,
)
from ..services.embedded_data import restore_pictures
from ..services.harness import HarnessServices
from ..services.harness_views import (
    describe_design,
    describe_edit,
    describe_job,
    describe_plan,
    describe_preview,
    list_job,
    show_design,
)
from .responses import compact_schema, failure, success

JsonObject = dict[str, Any]
ToolFunction = TypeVar("ToolFunction", bound=Callable[..., Any])

MAX_INLINE_IMAGE_BYTES = 1024 * 1024
MAX_INLINE_EXPORT_BYTES = 20_000

INSTRUCTIONS = """Design labels and print them on a label printer.
1. catlabel_printers_scan: its dpi, width_mm and default_label decide the design.
2. catlabel_design_create, then catlabel_design_apply with the last revision.
3. catlabel_preview_create, and look at the image.
4. catlabel_print_prepare makes a plan that no longer changes. Read its warnings.
5. catlabel_print_start prints it. Follow the harness's approval policy.
"submitted" means that the printer got the data. Nobody knows yet whether it printed, so never repeat an uncertain job by yourself."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
READ_RADIO = ToolAnnotations(read_only_hint=True, open_world_hint=True)
ADD = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, open_world_hint=False
)
CHANGE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, open_world_hint=False
)
PRINT = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=True,
)

_FIELDS = "\n".join(
    f"- {kind}: {', '.join(ELEMENT_FIELDS[kind])}"
    for kind in ("text", "image", "qrcode", "barcode", "shape", "html", "group")
)
APPLY_DESCRIPTION = f"""Change a saved design, all operations together or none. Also renames it, or moves it to a category (0 for none).

Every element takes x, y, width, height and rotation in document pixels, pageIndex, border_style and border_thickness. Besides:
{_FIELDS}
An image's src is the uri that catlabel_asset_import returned. {{{{ name }}}} in a text or code is filled from each record of set_batch, and {{{{ $date }}}}, {{{{ $date+7 }}}} and {{{{ $time }}}} on the day of printing."""


class Registry:
    def __init__(self, services: HarnessServices) -> None:
        self.services = services
        self._tools: list[Tool] = []
        self._add_tools()
        self.server = MCPServer(
            "CatLabel",
            version=__version__,
            instructions=INSTRUCTIONS,
            tools=self._tools,
        )
        self._add_resources()

    def _tool(
        self, annotations: ToolAnnotations, description: str | None = None
    ) -> Callable[[ToolFunction], ToolFunction]:
        def add(function: ToolFunction) -> ToolFunction:
            tool = Tool.from_function(
                function,
                description=description or inspect.getdoc(function),
                annotations=annotations,
                structured_output=False,
            )
            tool.parameters = compact_schema(tool.parameters)
            self._tools.append(tool)
            return function

        return add

    async def _run(
        self,
        call: Callable[[], object],
        attach: Callable[[JsonObject], list[Any]] = lambda _: [],
    ) -> CallToolResult:
        try:
            result = call()
            if inspect.isawaitable(result):
                result = await result
            if isinstance(result, BaseModel):
                result = result.model_dump()
            data = cast(JsonObject, result)
            return success(data, *attach(data))
        except Exception as error:
            return failure(error)

    def _image(self, artifact_id: str) -> list[Any]:
        artifact = self.services.artifacts.get(artifact_id)
        link = ResourceLink(
            name="Full image",
            uri=artifact["uri"],
            mime_type=artifact["mime_type"],
            size=artifact["size_bytes"],
        )
        if artifact["size_bytes"] > MAX_INLINE_IMAGE_BYTES:
            return [link]
        data = self.services.artifacts.read_bytes(artifact_id)
        encoded = base64.b64encode(data).decode("ascii")
        return [ImageContent(data=encoded, mime_type="image/png"), link]

    def _export(self, design_id: int) -> JsonObject:
        exported = self.services.export_design(design_id)
        content = canonical_bytes(exported)
        artifact = self.services.artifacts.put_bytes(
            content, mime_type="application/json", kind="export"
        )
        short = len(content) <= MAX_INLINE_EXPORT_BYTES
        return {
            "uri": f"catlabel://exports/{artifact['id']}",
            "size_bytes": len(content),
            **(
                {"export": exported}
                if short
                else {
                    "note": "Too large to show. Read the uri as a resource within a "
                    "day, or ask the user to export the design from the editor."
                }
            ),
        }

    def _add_tools(self) -> None:
        service = self.services
        engine = service.engine
        run, tool = self._run, self._tool

        @tool(READ)
        async def catlabel_server_info() -> CallToolResult:
            """Show the version and how long plans, previews and jobs are kept."""
            return await run(
                lambda: {
                    "name": "CatLabel",
                    "version": __version__,
                    "protocols": ["2026-07-28", "2025-11-25"],
                    "plan_minutes": 15,
                    "preview_hours": 24,
                    "job_days": 90,
                }
            )

        @tool(READ)
        async def catlabel_catalog_get(
            kind: CatalogKind, query: str | None = None, id: str | None = None
        ) -> CallToolResult:
            """List fonts, label templates, presets of label sizes or printer models.

            query keeps what contains its words. id gives all details of one model or
            template. schema describes a whole document.
            """

            def read() -> JsonObject:
                found = read_catalog(engine, kind, query, id)
                if kind == "schema":
                    found["document"] = compact_schema(found["document"])
                return found

            return await run(read)

        @tool(READ)
        async def catlabel_design_list(
            limit: int = 100, after_id: int = 0
        ) -> CallToolResult:
            """List saved designs. next_after_id continues a long list."""
            return await run(
                lambda: projects.list_project_summaries(
                    limit, after_id, db_engine=engine
                )
            )

        @tool(READ)
        async def catlabel_design_get(
            design_id: int, all_records: bool = False
        ) -> CallToolResult:
            """Read a saved design: its revision and its content in document pixels.

            A name that starts with catlabel://embedded/ stands for a picture inside the
            design, and can be used again in it. batchRecords has the first 20 records.
            """
            return await run(
                lambda: show_design(
                    service.get_design(design_id), all_records=all_records
                )
            )

        @tool(ADD)
        async def catlabel_design_create(
            name: str,
            width_mm: float = 48,
            height_mm: float = 25,
            dpi: float = 203,
            category_id: int | None = None,
            document: JsonObject | None = None,
            preset_id: int | None = None,
            is_rotated: bool = False,
        ) -> CallToolResult:
            """Create a saved design from a preset, a size or a whole document.

            Start pre-cut labels from a preset: it sets size and orientation. Without one,
            use is_rotated when the label reads along the roll, so height_mm spans the print head.
            Give the printer's dpi from catlabel_printers_scan, or a plan cannot be prepared.
            """

            def create() -> JsonObject:
                warnings: list[str] = []
                if preset_id is not None and document is not None:
                    raise ValueError("Supply preset_id or document, not both.")
                if document is not None:
                    value = normalize_document(restore_pictures(document))
                    for element in cast(list[JsonObject], document.get("items") or []):
                        check_element(element, warnings=warnings)
                elif preset_id is not None:
                    value = service.document_from_preset(preset_id, dpi)
                else:
                    value = create_document(
                        width_mm, height_mm, dpi, is_rotated=is_rotated
                    )
                return _with_warnings(save_copy(name, value, category_id), warnings)

            return await run(create)

        def save_copy(
            name: str, document: JsonObject, category_id: int | None
        ) -> JsonObject:
            saved = projects.create_project(
                projects.ProjectCreate(
                    name=name, canvas_state=document, category_id=category_id or None
                ),
                db_engine=engine,
            )
            assert saved.id is not None
            return describe_design(service.get_design(saved.id))

        @tool(CHANGE, APPLY_DESCRIPTION)
        async def catlabel_design_apply(
            design_id: int,
            expected_revision: int,
            operations: list[EditOperation] | None = None,
            name: str | None = None,
            category_id: int | None = None,
        ) -> CallToolResult:
            def apply() -> JsonObject:
                before = service.get_design(design_id)
                # A later revision explains a missing element better than "not found".
                projects.require_revision(before["revision"], expected_revision)
                warnings: list[str] = []
                changes: JsonObject = {}
                if name is not None:
                    changes["name"] = name
                if category_id is not None:
                    changes["category_id"] = category_id or None
                if operations:
                    document = before["canvas_state"]
                    edits = [op.model_dump(exclude_none=True) for op in operations]
                    changes["canvas_state"] = apply_operations(
                        document,
                        restore_pictures(edits, document),
                        warnings=warnings,
                    )
                if not changes:
                    raise ValueError("Supply operations, a name or a category_id.")
                projects.update_project(
                    design_id,
                    projects.ProjectUpdate(
                        **changes, expected_revision=expected_revision
                    ),
                    db_engine=engine,
                )
                after = service.get_design(design_id)
                return _with_warnings(describe_edit(before, after), warnings)

            return await run(apply)

        @tool(ADD)
        async def catlabel_design_copy(design_id: int, name: str) -> CallToolResult:
            """Copy a design under a new name. The original stays as it is."""

            def copy_design() -> JsonObject:
                source = service.get_design(design_id)
                document = normalize_document(source["canvas_state"])
                return save_copy(name, document, source["category_id"])

            return await run(copy_design)

        @tool(READ)
        async def catlabel_design_export(design_id: int) -> CallToolResult:
            """Export a design with its pictures as JSON that CatLabel can import elsewhere."""

            def attach(data: JsonObject) -> list[Any]:
                return [
                    ResourceLink(
                        name="Exported design",
                        uri=data["uri"],
                        mime_type="application/json",
                        size=data["size_bytes"],
                    )
                ]

            return await run(lambda: self._export(design_id), attach)

        @tool(READ)
        async def catlabel_categories_list() -> CallToolResult:
            """List the categories of saved designs."""
            return await run(
                lambda: {
                    "categories": [
                        category.model_dump(exclude_none=True)
                        for category in projects.list_categories(db_engine=engine)
                    ]
                }
            )

        @tool(CHANGE)
        async def catlabel_category_upsert(
            name: str | None = None,
            category_id: int | None = None,
            parent_id: int | None = None,
        ) -> CallToolResult:
            """Create a category, or change the one with category_id.

            What is left out stays as it is. A parent_id of 0 moves it to the top level.
            """

            def save() -> object:
                changes: JsonObject = {}
                if name is not None:
                    changes["name"] = name
                if parent_id is not None:
                    changes["parent_id"] = parent_id or None
                if category_id is None:
                    return projects.create_category(
                        projects.CategoryCreate(**{"name": None, **changes}),
                        db_engine=engine,
                    )
                return projects.update_category(
                    category_id, projects.CategoryUpdate(**changes), db_engine=engine
                )

            return await run(save)

        @tool(ADD)
        async def catlabel_asset_import(
            base64_data: str,
            mime_type: Literal[
                "image/png", "image/jpeg", "image/webp", "application/pdf"
            ],
            dpi: Annotated[float, Field(ge=72, le=600)] = 203,
        ) -> CallToolResult:
            """Import a picture, or each page of a PDF. Use the uri as the src of an image element.

            Give the bytes in base64. Paths and web addresses are not read. At the
            design's dpi, the returned width and height show a PDF page in its real size.
            """
            return await run(lambda: service.import_asset(base64_data, mime_type, dpi))

        @tool(ADD)
        async def catlabel_preview_create(
            design_id: int, expected_revision: int, pages: list[int] | None = None
        ) -> CallToolResult:
            """Draw a saved design as it will be printed, and show the first label.

            pages counts from 0. All labels are kept under preview_id for a day.
            """

            async def create() -> JsonObject:
                return describe_preview(
                    await service.preview(design_id, expected_revision, pages), 0
                )

            return await run(create, lambda data: self._image(data["artifact_id"]))

        @tool(READ)
        async def catlabel_preview_get(
            preview_id: str, image_index: int = 0
        ) -> CallToolResult:
            """Show another label of a preview.

            image_index counts from 0: the pages of the first record, then of the next.
            """
            return await run(
                lambda: describe_preview(service.get_preview(preview_id), image_index),
                lambda data: self._image(data["artifact_id"]),
            )

        @tool(READ)
        async def catlabel_artifact_get(artifact_id: str) -> CallToolResult:
            """Show an imported picture or a label of a preview by its id."""
            return await run(
                lambda: service.artifacts.get(artifact_id),
                lambda data: (
                    self._image(data["id"]) if data["mime_type"] == "image/png" else []
                ),
            )

        @tool(READ_RADIO)
        async def catlabel_printers_scan() -> CallToolResult:
            """Look for printers. They must be switched on and near.

            Each has its dpi, the width_mm that it prints, and often a default_label.
            Several models share the name of an unrecognized one: ask the user which of
            its detection_candidates it is, and save that as chosen_model.
            """

            async def scan() -> JsonObject:
                found = await printers.scan_printers(db_engine=engine)
                devices = found.pop("unrecognized")
                shared = [item for item in devices if "detection_candidates" in item]
                return {
                    **found,
                    "unrecognized": shared,
                    "other_devices": len(devices) - len(shared),
                }

            return await run(scan)

        @tool(READ)
        async def catlabel_printer_get(printer_address: str) -> CallToolResult:
            """Read the settings saved for a printer. Null means the printer's default."""
            return await run(
                lambda: printers.get_printer_profile(printer_address, db_engine=engine)
            )

        @tool(CHANGE)
        async def catlabel_printer_profile_update(
            printer_address: str, settings: printers.PrinterProfileUpdate
        ) -> CallToolResult:
            """Save settings for a printer. Plans that exist keep their own."""
            return await run(
                lambda: printers.update_printer_profile(
                    printer_address, settings, db_engine=engine
                )
            )

        @tool(ADD)
        async def catlabel_print_prepare(
            preview_id: str,
            expected_preview_hash: str,
            printer_address: str,
            copies: int | None = None,
        ) -> CallToolResult:
            """Make a plan from a preview: these images, this printer, these settings.

            Nothing is sent. The plan can be started for 15 minutes.
            """

            async def prepare() -> JsonObject:
                return describe_plan(
                    await service.prepare(
                        preview_id, expected_preview_hash, printer_address, copies
                    )
                )

            return await run(prepare)

        @tool(PRINT)
        async def catlabel_print_start(
            plan_id: str, expected_plan_hash: str, idempotency_key: str
        ) -> CallToolResult:
            """Print a plan. This uses paper.

            Choose a new idempotency_key for each print. The same key returns the same
            job and never prints twice. If nothing was sent, retry with a new key.
            """

            async def start() -> JsonObject:
                return describe_job(
                    await service.jobs.start(
                        plan_id, expected_plan_hash, idempotency_key, service.principal
                    )
                )

            return await run(start)

        @tool(READ)
        async def catlabel_job_get(job_id: str) -> CallToolResult:
            """Read how far a print got. "submitted" does not prove that it came out."""
            return await run(
                lambda: describe_job(service.jobs.job_get(job_id, service.principal))
            )

        @tool(READ)
        async def catlabel_jobs_list(
            limit: int = 20, after_id: str | None = None
        ) -> CallToolResult:
            """List prints, the newest first. next_after_id continues a long list."""

            def list_jobs() -> JsonObject:
                found = service.jobs.jobs_list(
                    service.principal, limit=limit, after_id=after_id
                )
                return {**found, "jobs": [list_job(job) for job in found["jobs"]]}

            return await run(list_jobs)

        @tool(ADD)
        async def catlabel_job_cancel(job_id: str) -> CallToolResult:
            """Cancel a print that has not been sent yet."""

            async def cancel() -> JsonObject:
                return describe_job(
                    await service.jobs.cancel(job_id, service.principal)
                )

            return await run(cancel)

    def _add_resources(self) -> None:
        server, service = self.server, self.services

        def read(artifact_id: str, mime_type: str) -> bytes:
            try:
                if service.artifacts.get(artifact_id)["mime_type"] == mime_type:
                    return service.artifacts.read_bytes(artifact_id)
            except ArtifactError as error:
                raise ResourceNotFoundError(error.message) from error
            raise ResourceNotFoundError("Artifact was not found.")

        @server.resource("catlabel://schema/document", mime_type="application/json")
        def document_schema() -> str:
            return json.dumps(read_catalog(service.engine, "schema")["document"])

        @server.resource("catlabel://artifacts/{artifact_id}", mime_type="image/png")
        def image(artifact_id: str) -> bytes:
            return read(artifact_id, "image/png")

        @server.resource(
            "catlabel://exports/{artifact_id}", mime_type="application/json"
        )
        def export(artifact_id: str) -> str:
            return read(artifact_id, "application/json").decode("utf-8")


def _with_warnings(data: JsonObject, warnings: list[str]) -> JsonObject:
    return {**data, "warnings": warnings} if warnings else data
