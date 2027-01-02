import re
from typing import Any

from ..manifest import VendorManifest, label_size
from .client import NiimbotClient
from .recipes import MODEL_NAMES


def _matches(alias: str, name: str) -> bool:
    """Accept the alias alone, or followed by a separator and a serial number."""
    pattern = r"[\s_-]?".join(map(re.escape, alias.split("_")))
    return re.match(rf"{pattern}(?=$|[\s_-])", name) is not None


class NiimbotManifest(VendorManifest):
    @property
    def vendor_id(self) -> str:
        return "niimbot"

    @property
    def display_name(self) -> str:
        return "Niimbot"

    def _darkness(self, *, highest: int, default: int) -> dict:
        return {
            "capabilities": {
                "speed": {"available": False},
                "energy": {"available": False},
                "density": {
                    "available": True,
                    "min": 1,
                    "max": highest,
                    "default": default,
                },
                "feed": {"available": False},
            },
            "default_energy": default,
            "max_density": highest,
        }

    def get_supported_models(self) -> list[dict]:
        fine = self._darkness(highest=3, default=2)
        wide = self._darkness(highest=5, default=3)
        return [
            self._model(
                "D110",
                "D11/D110",
                fine,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "D11_V1",
                "D11 with its first protocol",
                fine,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "D11S",
                "D11S (experimental, 203 DPI)",
                fine,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "D110_M",
                "D110_M (experimental)",
                wide,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "D11_H",
                "D11_H/D11 Pro (experimental)",
                wide,
                dpi=300,
                width_px=144,
                width_mm=12,
                label_width_px=177,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "D101",
                "D101",
                fine,
                width_px=192,
                width_mm=24,
                label_width_px=200,
                default_label=label_size(50, 25, is_rotated=True),
            ),
            self._model(
                "N1",
                "N1 (experimental)",
                fine,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 12, is_rotated=True),
            ),
            self._model(
                "B18",
                "B18",
                fine,
                width_px=96,
                width_mm=12,
                label_width_px=120,
                default_label=label_size(40, 14, is_rotated=True),
            ),
            self._model(
                "B1",
                "B1",
                wide,
                width_px=384,
                width_mm=48,
                label_width_px=400,
                default_label=label_size(50, 30),
            ),
            self._model(
                "B21",
                "B21/B21S",
                wide,
                width_px=384,
                width_mm=48,
                label_width_px=400,
                default_label=label_size(50, 30),
            ),
            self._model(
                "B1_PRO",
                "B1 Pro/B21 Pro (experimental)",
                wide,
                dpi=300,
                width_px=576,
                width_mm=48,
                label_width_px=591,
                default_label=label_size(50, 30),
            ),
            self._model(
                "B3S",
                "B3S/B24",
                wide,
                width_px=576,
                width_mm=72,
                label_width_px=600,
                default_label=label_size(70, 40),
            ),
            self._model(
                "M2_H",
                "M2_H (experimental)",
                wide,
                dpi=300,
                width_px=576,
                width_mm=48,
                label_width_px=591,
                default_label=label_size(50, 30),
            ),
        ]

    def _model(
        self, model_id: str, name: str, darkness: dict, *, dpi: int = 203, **size: Any
    ) -> dict:
        return {
            "vendor": "niimbot",
            "vendor_display": self.display_name,
            "media_type": "pre-cut",
            "protocol_family": "niimbot",
            "protocol_variant": next(iter(MODEL_NAMES[model_id].values())),
            "name": name,
            "model_id": model_id,
            "dpi": dpi,
            **size,
            **darkness,
        }

    def get_presets(self) -> list[dict]:
        return [
            {
                "name": "Pre-cut: Niimbot 30x15mm",
                "media_type": "pre-cut",
                "description": "Standard small Niimbot D-series label.",
                "width_mm": 30,
                "height_mm": 15,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot 40x12mm",
                "media_type": "pre-cut",
                "description": "Standard medium Niimbot D-series label.",
                "width_mm": 40,
                "height_mm": 12,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot 50x14mm",
                "media_type": "pre-cut",
                "description": "Standard large Niimbot D-series label.",
                "width_mm": 50,
                "height_mm": 14,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot 75x12mm",
                "media_type": "pre-cut",
                "description": "Long Niimbot D-series label.",
                "width_mm": 75,
                "height_mm": 12,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot Cable 109x12.5mm",
                "media_type": "pre-cut",
                "description": "Niimbot D-series cable wrap label.",
                "width_mm": 109,
                "height_mm": 12.5,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot B18 120x14mm",
                "media_type": "pre-cut",
                "description": "Niimbot B18 long label.",
                "width_mm": 120,
                "height_mm": 14,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot B-Series 40x14mm",
                "media_type": "pre-cut",
                "description": "Small B-series label.",
                "width_mm": 40,
                "height_mm": 14,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot B1/B21 50x30mm",
                "media_type": "pre-cut",
                "description": "Medium B-series label.",
                "width_mm": 50,
                "height_mm": 30,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot B1/B21 50x50mm",
                "media_type": "pre-cut",
                "description": "Square B-series label.",
                "width_mm": 50,
                "height_mm": 50,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Pre-cut: Niimbot B3S 70x40mm",
                "media_type": "pre-cut",
                "description": "Standard B3S/B24 label.",
                "width_mm": 70,
                "height_mm": 40,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
        ]

    def identify_device(
        self,
        name: str,
        device=None,
        mac: str | None = None,
    ) -> dict | None:
        normalized = re.sub(r"^NIIMBOT[\s_-]+", "", (name or "").strip().upper())
        matches = [
            (len(alias), model_id, variant)
            for model_id, aliases in MODEL_NAMES.items()
            for alias, variant in aliases.items()
            if _matches(alias, normalized)
        ]
        if not matches:
            return None
        _, model_id, variant = max(matches)
        model = next(
            model
            for model in self.get_supported_models()
            if model["model_id"] == model_id
        )
        return {**model, "protocol_variant": variant}

    def get_client(self, device, hardware_info: dict, profile, settings):
        return NiimbotClient(device, hardware_info, profile, settings)
