"""The printers that the generic driver knows, read from data/catalog.json."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache, cached_property, lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from ...protocol.families import get_protocol_definition
from ...protocol.family import ProtocolFamily
from ...protocol.types import ImageEncoding, ImagePipelineConfig
from ...raster import PixelFormat

CATALOG_PATH = Path(__file__).resolve().parent / "data" / "catalog.json"
_MAC_ADDRESS_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")


Score = tuple[int, int, int, int, int]


class WhitespaceMode(StrEnum):
    REMOVE = "remove"
    TRIM = "trim"
    PRESERVE = "preserve"


@lru_cache(maxsize=4096)
def _normalized_name(
    value: str,
    *,
    casefold: bool = False,
    whitespace_mode: WhitespaceMode = WhitespaceMode.REMOVE,
) -> str:
    if whitespace_mode is WhitespaceMode.PRESERVE:
        normalized = value
    elif whitespace_mode is WhitespaceMode.TRIM:
        normalized = value.strip()
    else:
        normalized = re.sub(r"\s+", "", value)
    return normalized.casefold() if casefold else normalized


def _normalized_mac(value: str | None) -> str:
    return re.sub(r"[^0-9A-F]", "", str(value or "").upper())


@dataclass(frozen=True)
class PaperPreset:
    key: str
    label: str
    paper_width_px: int
    render_width_px: int
    left_padding_px: int = 0
    paper_mode: str | None = None
    max_height_px: int | None = None
    render_height_px: int | None = None
    rotation_degrees: int = 0


@dataclass(frozen=True)
class DetectionRule:
    exact_names: tuple[str, ...] = ()
    prefixes: tuple[str, ...] = ()
    mac_suffixes: tuple[str, ...] = ()
    whitespace_mode: WhitespaceMode = WhitespaceMode.REMOVE
    manufacturer_data_suffixes: tuple[str, ...] = ()
    manufacturer_data_lengths: tuple[int, ...] = ()

    @cached_property
    def _folded_names(self) -> tuple[frozenset[str], tuple[str, ...]]:
        """The exact names and prefixes, ready for a quick look at many printers."""
        exact, prefixes = (
            tuple(filter(None, (self._normalized(name, True) for name in names)))
            for names in (self.exact_names, self.prefixes)
        )
        return frozenset(exact), prefixes

    def _normalized(self, name: str, casefold: bool) -> str:
        return _normalized_name(
            name, casefold=casefold, whitespace_mode=self.whitespace_mode
        )

    def knows_name(self, name: str) -> bool:
        return self._normalized(name, True) in self._folded_names[0]

    def _fits_address(self, address: str | None) -> bool:
        if not self.mac_suffixes:
            return True
        if not _MAC_ADDRESS_RE.match(str(address or "").strip()):
            return False
        mac = _normalized_mac(address)
        return any(mac.endswith(_normalized_mac(end)) for end in self.mac_suffixes)

    def _fits_manufacturer_data(self, data: Mapping[int, bytes] | None) -> bool:
        if not self.manufacturer_data_suffixes:
            return True
        suffixes = tuple(map(bytes.fromhex, self.manufacturer_data_suffixes))
        return any(
            len(value) in self.manufacturer_data_lengths and value.endswith(suffixes)
            for value in (data or {}).values()
        )

    def match_score(
        self,
        name: str,
        address: str | None,
        *,
        casefold: bool,
        manufacturer_data: Mapping[int, bytes] | None = None,
    ) -> Score | None:
        """Say how closely this rule fits a printer. None means that it does not."""
        known = self.knows_name(name) or self._normalized(name, True).startswith(
            self._folded_names[1]
        )
        if not (
            known
            and self._fits_address(address)
            and self._fits_manufacturer_data(manufacturer_data)
        ):
            return None
        candidate = self._normalized(name, casefold)
        return max(
            (
                *(
                    self._specificity(value, exact=True)
                    for value in self.exact_names
                    if candidate == self._normalized(value, casefold)
                ),
                *(
                    self._specificity(value, exact=False)
                    for value in self.prefixes
                    if candidate.startswith(self._normalized(value, casefold))
                ),
            ),
            default=None,
        )

    def _specificity(self, trigger: str, *, exact: bool) -> Score:
        name = self._normalized(trigger, False)
        return (
            len(name[:-1] if name.endswith(("-", "_")) else name),
            int(bool(self.mac_suffixes or self.manufacturer_data_suffixes)),
            int(exact),
            len(name),
            sum(1 for char in name if char.isupper()),
        )


@dataclass(frozen=True)
class PrinterModel:
    model_no: str
    head_name: str
    detection_rules: tuple[DetectionRule, ...]
    origin_ids: tuple[str, ...]
    protocol_family: ProtocolFamily
    protocol_variant: str | None
    image_pipeline: ImagePipelineConfig
    paper_presets: tuple[PaperPreset, ...]
    dev_dpi: int
    img_print_speed: int
    max_speed: int
    img_mtu: int
    interval_ms: int
    one_length: int
    post_print_feed_count: int
    use_spp: bool = False
    can_print_label: bool = False
    a4xii: bool = False
    # For light, normal and dark. Heat of zero leaves it to the printer.
    heat: tuple[int, int, int] = (0, 0, 0)
    density: tuple[int, int, int] | None = None
    # How a V5G printer lowers its density when it gets warm.
    density_control: str | None = None
    density_profile: str | None = None

    @property
    def width(self) -> int:
        return self.paper_presets[0].render_width_px

    def heat_at(self, darkness: int) -> int:
        """Return the heat for a darkness from 1 to 5. Zero leaves it to the printer."""
        return self.heat[_tier(darkness)]

    def density_at(self, darkness: int) -> int | None:
        """Return the density for a darkness from 1 to 5, if this model has one."""
        return None if self.density is None else self.density[_tier(darkness)]


def _tier(darkness: int) -> int:
    return 0 if darkness <= 2 else 2 if darkness >= 4 else 1


@dataclass(frozen=True)
class UnsupportedModel:
    """A printer that this driver must leave alone, by name."""

    model_no: str
    detection_rules: tuple[DetectionRule, ...]


class PrinterModelRegistry:
    def __init__(self, catalog: Mapping[str, Any]) -> None:
        papers = {
            key: PaperPreset(key=key, **paper)
            for key, paper in catalog["papers"].items()
        }
        self._app_names: Mapping[str, str] = catalog["apps"]
        self._models = tuple(_model(entry, papers) for entry in catalog["models"])
        self._other_drivers, self._unsupported = (
            tuple(
                UnsupportedModel(entry["model_no"], _detection_rules(entry))
                for entry in catalog[group]
            )
            for group in ("other_drivers", "unsupported")
        )
        self._by_key = {model.model_no.casefold(): model for model in self._models}

    @staticmethod
    @cache
    def load() -> PrinterModelRegistry:
        return PrinterModelRegistry(json.loads(CATALOG_PATH.read_text("utf-8")))

    @property
    def models(self) -> list[PrinterModel]:
        return list(self._models)

    def get(self, model_no: str) -> PrinterModel | None:
        return self._by_key.get(model_no.casefold())

    def detect_from_device_name(
        self,
        name: str,
        address: str | None = None,
        *,
        manufacturer_data: Mapping[int, bytes] | None = None,
    ) -> PrinterModel | None:
        """Return the model that the name fits best, or None if it is not clear."""
        for casefold in (False, True):
            supported, other_drivers, unsupported = (
                _matches(models, name, address, manufacturer_data, casefold=casefold)
                for models in (self._models, self._other_drivers, self._unsupported)
            )
            if not supported and not other_drivers and not unsupported:
                continue
            if not supported:
                return None
            best = supported[0].score
            if other_drivers and other_drivers[0].score >= best:
                return None
            if unsupported and _is_closer(unsupported[0].score, best):
                return None
            winners = [match.model for match in supported if match.score == best]
            same = all(model is winners[0] for model in winners)
            return winners[0] if same else None
        return None

    def candidates(
        self,
        name: str,
        address: str | None = None,
        *,
        manufacturer_data: Mapping[int, bytes] | None = None,
    ) -> list[PrinterModel]:
        """List the models that the name may stand for, the closest first.

        Two apps can give one name to different printers, so the closest match of each
        app counts.
        """

        def find(models: Iterable[_Detectable]) -> list[_Match]:
            return _matches(models, name, address, manufacturer_data, casefold=True)

        supported = find(self._models)
        unsupported = find(self._unsupported) if supported else []
        closest: dict[str, Score] = {}
        found: dict[str, PrinterModel] = {}
        for score, model in supported:
            if unsupported and _is_closer(unsupported[0].score, score):
                continue
            apps = model.origin_ids or ("",)
            for app in apps:
                closest.setdefault(app, score)
            if any(score >= closest[app] for app in apps):
                found.setdefault(model.model_no, model)
        return list(found.values())

    def knows_name(self, name: str) -> bool:
        """Whether the whole name is listed, rather than only how it begins."""
        return any(
            rule.knows_name(name)
            for model in self._models
            for rule in model.detection_rules
        )

    def apps(self, model: PrinterModel) -> list[str]:
        """Name the apps that the model is sold with."""
        return [self._app_names.get(app, app) for app in model.origin_ids]


def _detection_rules(entry: Mapping[str, Any]) -> tuple[DetectionRule, ...]:
    return tuple(
        DetectionRule(
            whitespace_mode=WhitespaceMode(entry.get("spaces", "remove")),
            **{key: tuple(values) for key, values in rule.items()},
        )
        for rule in entry["detection"]
    )


def _model(entry: Mapping[str, Any], papers: Mapping[str, PaperPreset]) -> PrinterModel:
    family = ProtocolFamily(entry["protocol_family"])
    pipeline = get_protocol_definition(family).behavior.default_image_pipeline
    encoding = ImageEncoding(entry.get("encoding", pipeline.encoding))
    density = entry.get("density")
    return PrinterModel(
        model_no=entry["model_no"],
        head_name=entry["name"],
        detection_rules=_detection_rules(entry),
        origin_ids=tuple(entry["apps"]),
        protocol_family=family,
        protocol_variant=entry.get("protocol_variant"),
        image_pipeline=ImagePipelineConfig((PixelFormat.BW1,), encoding),
        paper_presets=tuple(papers[key] for key in entry["papers"]),
        dev_dpi=entry["dpi"],
        img_print_speed=entry["speed"],
        max_speed=entry.get("max_speed", max(entry["speed"], 1)),
        img_mtu=entry["chunk_size"],
        interval_ms=entry["delay_ms"],
        one_length=entry["one_length"],
        post_print_feed_count=entry["post_print_feed_count"],
        use_spp=entry.get("use_spp", False),
        can_print_label=entry.get("can_print_label", False),
        a4xii=entry.get("a4xii", False),
        heat=tuple(entry.get("heat", (0, 0, 0))),
        density=density and tuple(density),
        density_control=entry.get("density_control"),
        density_profile=entry.get("density_profile"),
    )


_Detectable = PrinterModel | UnsupportedModel


def _is_closer(unsupported: Score, supported: Score) -> bool:
    """Whether a name rather belongs to a model that CatLabel cannot drive.

    A longer part of the name decides. If two apps know the same part, the name is
    taken for the supported model, as upstream does.
    """
    return unsupported[:2] > supported[:2]


class _Match(NamedTuple):
    score: Score
    model: Any


def _matches(
    models: Iterable[_Detectable],
    name: str,
    address: str | None,
    manufacturer_data: Mapping[int, bytes] | None,
    *,
    casefold: bool,
) -> list[_Match]:
    """Return the models whose rules fit this printer, the closest first."""
    found = [
        _Match(score, model)
        for model in models
        for rule in model.detection_rules
        if (
            score := rule.match_score(
                name, address, casefold=casefold, manufacturer_data=manufacturer_data
            )
        )
        is not None
    ]
    return sorted(found, key=lambda match: match.score, reverse=True)
