"""Small tool schemas and results, and one way to explain a failure."""

from __future__ import annotations

import json
import logging
from typing import Any, cast

from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError

from ..rendering.browser_stream import RenderError
from ..rendering.template import RenderBusyError
from ..services.artifacts import ArtifactError
from ..services.print_jobs import JobError
from ..services.printers import ServiceError
from ..services.projects import ProjectServiceError

JsonObject = dict[str, Any]
logger = logging.getLogger(__name__)

_STATUS_CODES = {
    400: "invalid_request",
    404: "not_found",
    409: "revision_conflict",
    422: "invalid_request",
    428: "revision_required",
}
# Here null is a value of its own: it removes a setting.
_NULL_IS_A_VALUE = frozenset({"PrinterProfileUpdate"})


def compact_schema(schema: JsonObject, *, keep_null: bool = False) -> JsonObject:
    """Drop what says nothing to a caller: titles, defaults of null and their type."""
    result: JsonObject = {}
    for key, value in schema.items():
        if key in {"properties", "$defs"}:
            result[key] = {
                name: compact_schema(
                    part, keep_null=keep_null or name in _NULL_IS_A_VALUE
                )
                for name, part in cast(dict[str, JsonObject], value).items()
            }
        elif key == "items" and isinstance(value, dict):
            result[key] = compact_schema(cast(JsonObject, value), keep_null=keep_null)
        elif key == "anyOf":
            result[key] = [
                compact_schema(part, keep_null=keep_null)
                for part in cast(list[JsonObject], value)
                if keep_null or part != {"type": "null"}
            ]
        elif (
            key != "title"
            and (key, value) != ("default", None)
            and (key, value) != ("additionalProperties", True)
        ):
            result[key] = value
    options = result.get("anyOf", [])
    if len(options) == 1:
        del result["anyOf"]
        result = {**options[0], **result}
    return result


def _as_text(value: JsonObject) -> TextContent:
    text = json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=str
    )
    return TextContent(text=text)


def success(data: JsonObject, *attachments: Any) -> CallToolResult:
    return CallToolResult(content=[_as_text(data), *attachments])


def explain_validation(error: ValidationError) -> str:
    """Name each wrong argument and why, without repeating its value."""
    problems: list[str] = []
    for problem in error.errors(include_url=False, include_input=False)[:5]:
        place = ".".join(str(part) for part in problem["loc"])
        reason = problem["msg"].removeprefix("Value error, ")
        problems.append(f"{place}: {reason}" if place else reason)
    return "; ".join(problems)


def _explain(error: Exception) -> JsonObject:
    if isinstance(error, (ArtifactError, JobError)):
        return {
            "code": error.code,
            "message": error.message,
            "retryable": error.retryable,
            "details": getattr(error, "details", None),
        }
    if isinstance(error, (ProjectServiceError, ServiceError)):
        detail = (
            cast(JsonObject, error.detail)
            if isinstance(error.detail, dict)
            else {"message": error.detail}
        )
        known = ("code", "message", "retryable")
        return {
            "code": detail.get("code")
            or _STATUS_CODES.get(error.status_code, "operation_failed"),
            "message": str(detail.get("message") or "The operation failed."),
            "retryable": bool(detail.get("retryable", error.status_code >= 500)),
            "details": {k: v for k, v in detail.items() if k not in known},
        }
    if isinstance(error, RenderBusyError):
        return {"code": "renderer_busy", "message": str(error), "retryable": True}
    if isinstance(error, TimeoutError):
        return {"code": "timeout", "message": str(error), "retryable": True}
    if isinstance(error, RenderError):
        return {"code": "render_failed", "message": str(error)}
    if isinstance(error, ValidationError):
        return {"code": "invalid_request", "message": explain_validation(error)}
    if isinstance(error, ValueError):
        return {"code": "invalid_request", "message": str(error)}
    logger.error("An MCP tool failed unexpectedly.", exc_info=error)
    return {
        "code": "internal_error",
        "message": "CatLabel could not do this. Its log says more.",
    }


def failure(error: Exception) -> CallToolResult:
    explained = {key: value for key, value in _explain(error).items() if value}
    return CallToolResult(content=[_as_text({"error": explained})], is_error=True)
