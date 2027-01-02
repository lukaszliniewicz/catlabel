"""Tool schemas without ballast, and validation errors a caller can act on."""

from __future__ import annotations

from typing import Any, cast

from pydantic import ValidationError

JsonObject = dict[str, Any]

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


def inline_definitions(schema: JsonObject) -> JsonObject:
    """Put each definition where it is used. Not every model server follows $ref."""
    definitions = cast(dict[str, Any], schema.get("$defs", {}))

    def inline(value: Any) -> Any:
        if isinstance(value, list):
            return [inline(part) for part in cast(list[Any], value)]
        if not isinstance(value, dict):
            return value
        fields = cast(JsonObject, value)
        if "$ref" in fields:
            return inline(definitions[fields["$ref"].rsplit("/", 1)[-1]])
        return {key: inline(part) for key, part in fields.items() if key != "$defs"}

    return inline(schema)


def explain_validation(error: ValidationError) -> str:
    """Name each wrong argument and why, without repeating its value."""
    problems: list[str] = []
    for problem in error.errors(include_url=False, include_input=False)[:5]:
        place = ".".join(str(part) for part in problem["loc"])
        reason = problem["msg"].removeprefix("Value error, ")
        problems.append(f"{place}: {reason}" if place else reason)
    return "; ".join(problems)
