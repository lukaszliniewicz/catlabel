"""Small tool results, and one way to explain a failure."""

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
from ..services.schemas import explain_validation

JsonObject = dict[str, Any]
logger = logging.getLogger(__name__)

_STATUS_CODES = {
    400: "invalid_request",
    404: "not_found",
    409: "revision_conflict",
    422: "invalid_request",
    428: "revision_required",
}


def _as_text(value: JsonObject) -> TextContent:
    text = json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=str
    )
    return TextContent(text=text)


def success(data: JsonObject, *attachments: Any) -> CallToolResult:
    return CallToolResult(content=[_as_text(data), *attachments])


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
