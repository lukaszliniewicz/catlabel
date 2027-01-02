"""Compare CatLabel's printer bytes and name detection with TiMini-Print's.

    python -m tools.compare_upstream --upstream /path/to/TiMini-Print

The pinned upstream commit and every accepted difference, with its reason, are in
checks/upstream-differences.json. A new difference fails, and so does an accepted
one that has changed or gone away, so the list always says what really differs.
After an intended change, --update records the new state of the listed ones.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DIFFERENCES = ROOT / "checks" / "upstream-differences.json"
KINDS = ("output", "detection")
ADDRESS = "AA:BB:CC:DD:EE:"


@dataclass(frozen=True)
class Difference:
    """A description, and a mark that changes whenever the difference does.

    Without a mark the comparison itself failed, and the list cannot accept that.
    """

    text: str
    mark: str | None


@dataclass
class Findings:
    """Differences by kind, for each model or name."""

    output: dict[str, Difference] = field(default_factory=dict)
    detection: dict[str, Difference] = field(default_factory=dict)
    compared: dict[str, int] = field(default_factory=dict)


def review(findings: Findings, accepted: list[dict[str, Any]]) -> list[str]:
    """Return what the accepted list does not explain, or explains in vain."""
    problems: list[str] = []
    for kind in KINDS:
        found: dict[str, Difference] = getattr(findings, kind)
        listed: dict[str, str] = {}
        for entry in accepted:
            for key, mark in entry.get(kind, {}).items():
                if key in listed:
                    problems.append(f"{kind}: {key} is listed more than once")
                listed[key] = mark
        for key in sorted(found.keys() | listed.keys()):
            if key not in found:
                problem = "no longer differs; remove it from the list"
            elif found[key].mark is None:
                problem = f"could not be compared: {found[key].text}"
            elif key not in listed:
                problem = f"differs: {found[key].text}"
            elif listed[key] != found[key].mark:
                problem = f"differs in another way than accepted: {found[key].text}"
            else:
                continue
            problems.append(f"{kind}: {key} {problem}")
    problems += [
        "An accepted difference has no reason"
        for entry in accepted
        if not str(entry.get("reason", "")).strip()
    ]
    return problems


def update(findings: Findings, accepted: list[dict[str, Any]]) -> None:
    """Give the listed differences their present marks. Add and remove nothing."""
    for entry in accepted:
        for kind in KINDS:
            found: dict[str, Difference] = getattr(findings, kind)
            marks: dict[str, str] = entry.get(kind, {})
            for key in marks.keys() & found.keys():
                marks[key] = found[key].mark or marks[key]


def _label(width: int, height: int | None) -> Image.Image:
    image = Image.new("L", (width, height or 48), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 4, width - 20, 30), fill=0)
    draw.line((0, 47, width, 40), fill=0)
    return image


def _joined(jobs: list[Any]) -> bytes:
    return b"".join(
        b"".join(step.data for step in job.steps) if job.steps else job.payload
        for job in jobs
    )


def _catlabel_output(
    hardware: dict[str, Any], address: str, pages: int, darkness: int | None
) -> bytes:
    client_module = import_module("catlabel.vendors.generic.client")
    models = import_module("catlabel.core.models")
    profile = models.PrinterProfile(mac_address=address, energy=darkness)
    device = SimpleNamespace(
        name=hardware["name"], address=address, paired=None, transport=None
    )
    # Leave the feed to the model. CatLabel's own 50 lines are a user setting.
    settings = models.Settings(feed_lines=None)
    client = client_module.GenericClient(device, hardware, profile, settings)
    paper = client._selected_paper()
    label = _label(paper.render_width_px, paper.render_height_px)
    # CatLabel turns the picture to suit the label, so hand it over turned back.
    label = label.rotate(paper.rotation_degrees, expand=True)
    jobs: list[Any] = []

    async def capture(_model: Any, _connection: Any, job: Any, **_: Any) -> None:
        jobs.append(job)

    with (
        patch.object(client_module, "send_prepared_job", new=capture),
        patch.object(client_module, "runtime_controller_for_device", return_value=None),
        patch.object(client_module.asyncio, "sleep", new=AsyncMock()),
    ):
        asyncio.run(
            client.print_images([label.copy() for _ in range(pages)], dither=False)
        )
    return _joined(jobs)


def _upstream_output(
    catalog: Any, model_key: str, pages: int, darkness: int | None
) -> bytes:
    formats = import_module("timiniprint.raster").PixelFormat
    dithering = import_module("timiniprint.rendering.dither").DitherMode
    renderer = import_module("timiniprint.rendering.renderer").PrintImageRenderer()
    build = import_module("timiniprint.printing.raster_job").build_raster_page_job
    settings = import_module("timiniprint.printing.settings").PrintSettings(
        blackening=darkness or 3
    )
    device = catalog.device_from_model(model_key)
    paper = device.profile.default_paper_preset
    raster = renderer.raster_set(
        _label(paper.render_width_px, paper.render_height_px).convert(
            "1", dither=Image.Dither.NONE
        ),
        (formats.BW1,),
        dither_mode=dithering.NONE,
    )
    return _joined(
        [
            build(
                device,
                raster,
                is_text=False,
                settings=settings,
                page_index=page,
                page_count=pages,
            )
            for page in range(1, pages + 1)
        ]
    )


def _describe(ours: bytes, theirs: bytes) -> str:
    pairs = zip(ours, theirs, strict=False)
    shared = min(len(ours), len(theirs))
    first = next((i for i, (a, b) in enumerate(pairs) if a != b), shared)
    excerpt = slice(max(0, first - 4), first + 8)
    return (
        f"from byte {first} ({len(ours)} bytes here, {len(theirs)} upstream): "
        f"{ours[excerpt].hex(' ')} instead of {theirs[excerpt].hex(' ')}"
    )


def _output_difference(
    catalog: Any, model_key: str, hardware: dict[str, Any], address: str
) -> Difference | None:
    texts: list[str] = []
    digest = hashlib.sha256()
    prints: list[tuple[int, int | None]] = [(1, None), (2, None)]
    density = hardware["capabilities"]["density"]
    levels = (density.get("min"), density.get("max"), density.get("allow_auto"))
    if density["available"] and levels == (1, 5, False):
        prints += [(1, 1), (1, 5)]
    for pages, darkness in prints:
        try:
            ours = _catlabel_output(hardware, address, pages, darkness)
            theirs = _upstream_output(catalog, model_key, pages, darkness)
        except Exception as error:
            return Difference(repr(error), None)
        digest.update(ours + theirs)
        if ours != theirs:
            level = f" at darkness {darkness}" if darkness else ""
            texts.append(f"{pages} label(s){level}, {_describe(ours, theirs)}")
    return Difference(texts[0], digest.hexdigest()[:12]) if texts else None


def _catalog_names(rules: Any) -> Iterator[tuple[str, str]]:
    for rule in rules:
        prefixes = [
            f"{prefix}1A" if prefix[-1] in "-_" else prefix for prefix in rule.prefixes
        ]
        for name in (*rule.exact_names, *prefixes):
            for suffix in rule.mac_suffixes or ("01",):
                yield name, suffix[-2:]


def _recognised(model: Any) -> tuple[dict[str, Any], str] | None:
    """Find a name and address that lead CatLabel to this model."""
    registry = import_module("catlabel.vendors").VendorRegistry
    for name, suffix in _catalog_names(model.detection_rules):
        hardware = registry.identify_device(name, None, ADDRESS + suffix)
        if hardware["model_id"] == model.model_no:
            return {**hardware, "name": name}, ADDRESS + suffix
    return None


def _compare_output(catalog: Any, models: list[Any], findings: Findings) -> None:
    upstream_keys = {model.model_key for model in catalog.models}
    missing = "upstream has no recipe with this name"
    findings.compared["output"] = 0
    for model in models:
        recognised = _recognised(model)
        if recognised is None:
            continue  # No printer reaches it. The detection comparison shows why.
        key = model.model_no
        findings.compared["output"] += 1
        if key not in upstream_keys:
            findings.output[key] = Difference(missing, missing)
        elif difference := _output_difference(catalog, key, *recognised):
            findings.output[key] = difference


def _compare_detection(catalog: Any, models: list[Any], findings: Findings) -> None:
    registry = import_module("catlabel.vendors").VendorRegistry
    # Ask for the names of upstream too, or a name lost here would go unnoticed.
    names = {
        pair
        for rules in (
            *(model.detection_rules for model in models),
            *(model.detections for model in catalog.models),
        )
        for pair in _catalog_names(rules)
    }
    findings.compared["detection"] = len(names)
    for name, suffix in sorted(names):
        address = ADDRESS + suffix
        hardware = registry.identify_device(name, None, address)
        known = hardware["vendor"] != "generic" or hardware["model_id"] != "generic"
        ours = [str(hardware["model_id"])] if known else []
        if known and hardware["vendor"] != "generic":
            # CatLabel has drivers of its own for these, with shorter model names.
            ours = [f"{hardware['vendor']}_{ours[0]}".lower()]
        theirs = [
            match.model.model_key for match in catalog.detect_model(name, address)
        ]
        # CatLabel names one model or none, so several candidates count as none.
        if ours != theirs and (ours or len(theirs) == 1):
            text = (
                f"{' or '.join(ours) or 'unknown'} instead of "
                f"{' or '.join(theirs) or 'unknown'}"
            )
            key = name if suffix == "01" else f"{name} ({suffix})"
            findings.detection[key] = Difference(text, text)


def compare(upstream: Path) -> Findings:
    # Before any installed version of TiMini-Print.
    sys.path.insert(0, str(upstream))
    catalog = import_module("timiniprint.devices.catalog").PrinterCatalog.load()
    registry = import_module("catlabel.vendors.generic.models").PrinterModelRegistry
    models = registry.load().models
    findings = Findings()
    _compare_output(catalog, models, findings)
    _compare_detection(catalog, models, findings)
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--all", action="store_true", help="list accepted ones too")
    parser.add_argument("--update", action="store_true", help="renew accepted ones")
    options = parser.parse_args()
    config = json.loads(DIFFERENCES.read_text(encoding="utf-8"))
    upstream = options.upstream.resolve()
    revision = subprocess.run(
        ["git", "-C", str(upstream), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    if revision != config["commit"]:
        print(f"Check out upstream commit {config['commit']} (found {revision}).")
        return 2
    with tempfile.TemporaryDirectory(prefix="catlabel-compare-") as scratch:
        os.environ["CATLABEL_DATA_DIR"] = scratch
        findings = compare(upstream)
    for kind in KINDS:
        found: dict[str, Difference] = getattr(findings, kind)
        print(f"{kind}: {findings.compared[kind]} compared, {len(found)} differ")
        for key in sorted(found) if options.all else ():
            print(f"  {key}: {found[key].text}")
    if options.update:
        update(findings, config["differences"])
        text = json.dumps(config, indent=2, ensure_ascii=False)
        DIFFERENCES.write_text(f"{text}\n", encoding="utf-8")
    problems = review(findings, config["differences"])
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
