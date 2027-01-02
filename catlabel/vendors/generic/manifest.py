from typing import Any

from ...protocol.families import get_protocol_behavior
from ...protocol.families.v5g import V5G_DENSITY_MAX, V5G_DENSITY_MIN
from ..manifest import VendorManifest
from ..utils import _registry_models, extract_raw_hardware_info
from .client import GenericClient
from .models import PrinterModelRegistry


def _papers(model: Any) -> list[dict]:
    """List the papers of a printer that takes several of the same type."""
    modes = [paper.paper_mode for paper in model.paper_presets]
    if len(set(modes)) == len(modes):
        return []  # The paper mode alone says which one is meant.
    return [
        {
            "key": paper.key,
            "label": paper.label,
            "paper_mode": paper.paper_mode,
            "width_px": paper.render_width_px,
            "height_px": paper.render_height_px,
            "rotation": paper.rotation_degrees,
        }
        for paper in model.paper_presets
    ]


class GenericManifest(VendorManifest):
    @property
    def vendor_id(self) -> str:
        return "generic"

    @property
    def display_name(self) -> str:
        return "Generic / Cat Printers"

    def _build_capabilities(self, raw_info: dict) -> dict:
        protocol_family = str(raw_info.get("protocol_family") or "").lower()
        if protocol_family == "phomemo_esc":
            return {
                "speed": {"available": False},
                "energy": {"available": False},
                "density": {
                    "available": True,
                    "min": 1,
                    "max": 5,
                    "default": None,
                    "allow_auto": True,
                    "scale": "level",
                },
                "feed": {"available": False},
            }
        if protocol_family in {"luck_normal", "luck_normal_a4"}:
            minimum = raw_info.get("min_density")
            maximum = raw_info.get("max_density")
            default = raw_info.get("default_density")
            return {
                "speed": {"available": False},
                "energy": {"available": False},
                "density": {
                    "available": True,
                    "min": 1 if minimum is None else minimum,
                    "max": 5 if maximum is None else maximum,
                    "default": 3 if default is None else default,
                    "allow_auto": False,
                    "scale": "level",
                },
                "feed": {"available": False},
            }
        if protocol_family == "yk_astra_p1":
            return {
                "speed": {
                    "available": True,
                    "min": 0,
                    "max": min(255, int(raw_info.get("max_speed", 25))),
                    "default": raw_info.get("default_speed", 25),
                },
                "energy": {"available": False},
                "density": {
                    "available": True,
                    "min": raw_info.get("min_density", 5),
                    "max": raw_info.get("max_density", 13),
                    "default": raw_info.get("default_density", 9),
                    "allow_auto": False,
                    "scale": "level",
                },
                "feed": {"available": False},
            }
        if protocol_family == "v5g":
            return {
                "speed": {"available": False},
                "energy": {"available": False},
                "density": {
                    "available": True,
                    "min": V5G_DENSITY_MIN,
                    "max": V5G_DENSITY_MAX,
                    "default": raw_info.get("default_density"),
                    "recommended_min": raw_info.get("min_density"),
                    "recommended_max": raw_info.get("max_density"),
                    "allow_auto": True,
                    "scale": "raw",
                },
                "feed": {"available": False},
            }
        controls = (
            get_protocol_behavior(protocol_family).print_controls_for(
                raw_info.get("protocol_variant")
            )
            or ()
        )
        # A level does nothing if the model has the same heat or density for all.
        has_darkness = (
            "darkness" in controls
            or ("heat" in controls and raw_info["min_energy"] < raw_info["max_energy"])
            or (
                "density" in controls
                and raw_info["min_density"] != raw_info["max_density"]
            )
        )
        return {
            "speed": {
                "available": "speed" in controls,
                "min": 0,
                "max": raw_info.get("max_speed", 100),
                "default": raw_info.get("default_speed", 0),
            },
            "energy": {"available": False},
            "density": {
                "available": has_darkness,
                "min": 1,
                "max": 5,
                "default": 3,
                "allow_auto": False,
                "scale": "level",
            },
            "feed": {"available": "feed" in controls, "default": 50},
        }

    def get_supported_models(self) -> list[dict]:
        registry = PrinterModelRegistry.load()
        results: list[dict] = []
        seen = set()

        for model in _registry_models(registry):
            raw = extract_raw_hardware_info(model)
            if raw["vendor"] in ("niimbot", "phomemo"):
                continue

            if raw["model_id"] in seen:
                continue
            seen.add(raw["model_id"])

            raw["vendor_display"] = self.display_name
            raw["capabilities"] = self._build_capabilities(raw)
            raw["papers"] = _papers(model)
            results.append(raw)

        return results

    def get_presets(self) -> list[dict]:
        return [
            {
                "name": "Roll: Standard Square (48x48mm)",
                "media_type": "continuous",
                "description": "Default full-width square for continuous rolls.",
                "width_mm": 48,
                "height_mm": 48,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Roll: Narrow Tag (48x12mm)",
                "media_type": "continuous",
                "description": "Generic roll preset with full width and 12mm height.",
                "width_mm": 48,
                "height_mm": 12,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Roll: Narrow Tag (48x15mm)",
                "media_type": "continuous",
                "description": "Short horizontal tag for lists/names. Prints fast, saves tape.",
                "width_mm": 48,
                "height_mm": 15,
                "is_rotated": False,
                "split_mode": False,
                "border": "cut_line",
            },
            {
                "name": "Roll: Small Item / Gridfinity (30x12mm)",
                "media_type": "continuous",
                "description": "Small centered label.",
                "width_mm": 30,
                "height_mm": 12,
                "is_rotated": False,
                "split_mode": False,
                "border": "box",
            },
            {
                "name": "Roll: Long Banner (48x100mm)",
                "media_type": "continuous",
                "description": "Landscape banner for continuous rolls.",
                "width_mm": 100,
                "height_mm": 48,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Roll: Cable Flag (30x48mm)",
                "media_type": "continuous",
                "description": "Fold-over cable flag.",
                "width_mm": 30,
                "height_mm": 48,
                "is_rotated": False,
                "split_mode": False,
                "border": "cut_line",
            },
            {
                "name": "A6 Shipping (105x148mm)",
                "media_type": "continuous",
                "description": "Giant multi-strip decal for A6 shipping labels.",
                "width_mm": 105,
                "height_mm": 148,
                "is_rotated": False,
                "split_mode": True,
                "border": "none",
            },
        ]

    def identify_device(
        self, name: str, device=None, mac: str | None = None
    ) -> dict | None:
        registry = PrinterModelRegistry.load()
        model = None

        match = None
        if device and hasattr(device, "model") and device.model:
            model = device.model
        else:
            match = registry.detect_with_origin(
                name, mac, manufacturer_data=getattr(device, "manufacturer_data", None)
            )
            model = match.model if match else None

        if model:
            raw = extract_raw_hardware_info(model)
            if match is not None:
                raw["protocol_family"] = match.protocol_family.value
                raw["protocol_variant"] = match.protocol_variant
            if raw["vendor"] not in ("niimbot", "phomemo"):
                raw["vendor_display"] = self.display_name
                raw["papers"] = _papers(model)
                raw["capabilities"] = self._build_capabilities(raw)
                return raw

        return None

    def get_fallback_info(self) -> dict:
        raw = {
            "name": "Generic Printer",
            "vendor": "generic",
            "width_px": 384,
            "width_mm": 48.0,
            "dpi": 203,
            "model": "generic",
            "model_no": "generic",
            "model_id": "generic",
            "default_speed": 0,
            "default_energy": 5000,
            "min_energy": 1,
            "max_energy": 65535,
            "max_speed": 100,
            "max_density": None,
            "media_type": "continuous",
            "protocol_family": "legacy",
        }
        raw["vendor_display"] = self.display_name
        raw["capabilities"] = {
            "speed": {"available": True, "min": 0, "max": 100, "default": 0},
            # Only the heat itself can be offered without knowing the model.
            "energy": {
                "available": True,
                "min": 1,
                "max": 65535,
                "step": 500,
                "default": 5000,
            },
            "density": {"available": False},
            "feed": {"available": True, "default": 50},
        }
        return raw

    def get_client(self, device, hardware_info: dict, profile, settings):
        return GenericClient(device, hardware_info, profile, settings)
