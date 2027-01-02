"""Pictures inside a design: as data, by a short name, or kept in the artifact store."""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Callable, Iterator
from typing import Any, cast

MANAGED_PICTURE = "catlabel://artifacts/"
_SHORTEST = 200
_EMBEDDED = re.compile(
    rf"data:[\w.+-]+/[\w.+-]+(?:;[\w.=-]+)*,[^\"'\s<>)]{{{_SHORTEST},}}"
)
_NAME = re.compile(r"catlabel://embedded/([0-9a-f]{16})[^\"'\s<>)]*")


def _map_strings(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return change(value)
    if isinstance(value, list):
        return [_map_strings(part, change) for part in cast(list[Any], value)]
    if isinstance(value, dict):
        fields = cast(dict[str, Any], value)
        return {key: _map_strings(part, change) for key, part in fields.items()}
    return value


def _name(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def _find(text: str, replace: Callable[[str], str]) -> str:
    # The value of a field may be one picture, and an SVG can contain spaces.
    if text.startswith("data:") and len(text) >= _SHORTEST:
        return replace(text)
    return _EMBEDDED.sub(lambda match: replace(match[0]), text)


def name_pictures(value: Any) -> Any:
    """Replace the data of each picture by a name that restore_pictures understands."""

    def describe(data: str) -> str:
        kind = re.split("[;,]", data[5:100], maxsplit=1)[0]
        return f"catlabel://embedded/{_name(data)}?type={kind}&bytes={len(data)}"

    return _map_strings(value, lambda text: _find(text, describe))


def restore_pictures(value: Any, design: Any = None) -> Any:
    """Put the pictures of a design back where something names them."""
    pictures: dict[str, str] | None = None

    def remember(data: str) -> str:
        assert pictures is not None
        pictures[_name(data)] = data
        return data

    def restore(match: re.Match[str]) -> str:
        nonlocal pictures
        if pictures is None:
            pictures = {}
            _map_strings(design, lambda text: _find(text, remember))
        try:
            return pictures[match[1]]
        except KeyError:
            raise ValueError(
                "catlabel://embedded/ names a picture that is not in this design. "
                "Import the picture with catlabel_asset_import, or copy the design "
                "that has it."
            ) from None

    return _map_strings(value, lambda text: _NAME.sub(restore, text))


def managed_pictures(elements: object) -> Iterator[dict[str, Any]]:
    """Find each element, also in groups, that shows a picture of the artifact store."""
    pending = [elements]
    while pending:
        part = pending.pop()
        if isinstance(part, list):
            pending.extend(cast(list[object], part))
        elif isinstance(part, dict):
            element = cast(dict[str, Any], part)
            src = element.get("src")
            if isinstance(src, str) and src.startswith(MANAGED_PICTURE):
                yield element
            pending.append(element.get("children"))


def embed_pictures(elements: object, read: Callable[[str], bytes]) -> None:
    """Replace each reference to the artifact store by the picture itself."""
    for element in managed_pictures(elements):
        data = base64.b64encode(read(element["src"].removeprefix(MANAGED_PICTURE)))
        element["src"] = "data:image/png;base64," + data.decode("ascii")
