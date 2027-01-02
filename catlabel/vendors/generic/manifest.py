from ...protocol.families import get_protocol_behavior
from ...protocol.families.v5g import V5G_DENSITY_MAX, V5G_DENSITY_MIN
from ...protocol.family import ProtocolFamily
from ...protocol.types import PaperMode
from ..manifest import VendorManifest
from .client import GenericClient
from .models import PrinterModel, PrinterModelRegistry

_PRINTMASTER_NOTE = (
    "PrintMaster recipe and reply handling verified with fixtures; "
    "physical printing is unverified."
)


def _papers(model: PrinterModel) -> list[dict]:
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


def _paper_modes(model: PrinterModel) -> list[str]:
    behavior = get_protocol_behavior(model.protocol_family)
    modes = [paper.paper_mode for paper in model.paper_presets if paper.paper_mode]
    if modes:
        return list(dict.fromkeys(modes))
    resolve = behavior.supported_paper_modes_resolver
    if resolve is not None:
        return [mode.value for mode in resolve(model.protocol_variant)]
    return [mode.value for mode in behavior.supported_paper_modes]


def _hardware_info(model: PrinterModel) -> dict:
    name = model.head_name.strip().strip("-_") or model.model_no
    is_printmaster = (
        model.protocol_family is ProtocolFamily.PHOMEMO_ESC
        and model.protocol_variant in {"printmaster_m110", "printmaster_m120"}
    )
    heat = (0, 0, 0)
    if any(model.heat):
        # Some printers use more heat for the light level than for the normal one.
        minimum = max(1, min(model.heat))
        heat = (minimum, max(minimum, model.heat[1] or 5000), max(model.heat))
    density = model.density
    return {
        "name": f"{name} (PrintMaster, experimental)" if is_printmaster else name,
        "support_state": "experimental" if is_printmaster else "supported",
        "support_note": _PRINTMASTER_NOTE if is_printmaster else None,
        "vendor": "generic",
        "width_px": model.width,
        "width_mm": round(model.width / model.dev_dpi * 25.4, 1),
        "dpi": model.dev_dpi,
        "model": model.model_no,
        "model_no": model.model_no,
        "model_id": model.model_no,
        "default_speed": model.img_print_speed,
        "min_energy": heat[0],
        "default_energy": heat[1],
        "max_energy": heat[2],
        "max_speed": model.max_speed,
        "min_density": density and min(density),
        "default_density": density and density[1],
        "max_density": density and max(density),
        "media_type": "continuous",
        "protocol_family": model.protocol_family.value,
        "protocol_variant": model.protocol_variant,
        "supported_paper_modes": [
            {"value": mode, "label": PaperMode(mode).label}
            for mode in _paper_modes(model)
        ],
    }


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
        return [self._describe(model) for model in PrinterModelRegistry.load().models]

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
        model = PrinterModelRegistry.load().detect_from_device_name(
            name, mac, manufacturer_data=getattr(device, "manufacturer_data", None)
        )
        return None if model is None else self._describe(model)

    def find_candidates(
        self, name: str, device=None, mac: str | None = None
    ) -> list[dict]:
        models = PrinterModelRegistry.load().candidates(
            name, mac, manufacturer_data=getattr(device, "manufacturer_data", None)
        )
        return [self._describe(model) for model in models]

    def knows_name(self, name: str) -> bool:
        return PrinterModelRegistry.load().knows_name(name)

    def _describe(self, model: PrinterModel) -> dict:
        raw = _hardware_info(model)
        raw["vendor_display"] = self.display_name
        raw["apps"] = PrinterModelRegistry.load().apps(model)
        raw["capabilities"] = self._build_capabilities(raw)
        raw["papers"] = _papers(model)
        return raw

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
