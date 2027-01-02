from ..manifest import VendorManifest, label_size
from .client import PhomemoClient


class PhomemoManifest(VendorManifest):
    @property
    def vendor_id(self) -> str:
        return "phomemo"

    @property
    def display_name(self) -> str:
        return "Phomemo"

    def _controls(self, *, darkness: int = 8, normal: int = 6, feed=False) -> dict:
        """Describe the settings that a printer's recipe really uses."""
        return {
            "capabilities": {
                "speed": {"available": False},
                "energy": {"available": False},
                "density": {
                    "available": darkness > 0,
                    "min": 1,
                    "max": darkness,
                    "default": normal,
                },
                "feed": {"available": feed, "max": 255, "default": 32},
            },
            "default_energy": normal,
            "max_density": darkness,
        }

    def get_supported_models(self) -> list[dict]:
        base = {
            "vendor": "phomemo",
            "vendor_display": self.display_name,
        }
        plain = {**base, **self._controls()}
        compact = {**base, **self._controls(darkness=4, normal=2)}
        with_feed = {**base, **self._controls(feed=True)}
        tape = {**base, **self._controls(darkness=0)}
        # Selected upstream correction 3bd80ba (included in pinned 7be93f5):
        # M110/M120 redirect to PrintMaster; M220 is unsupported. Do not assign
        # their names, or the former unconfirmed M221/M260 aliases, to compact
        # Phomemo. The pure recipes remain reference fixtures, not model claims.
        return [
            {
                **tape,
                "name": "P12 / P12 Pro",
                "model_id": "P12",
                "width_px": 96,
                "width_mm": 12,
                "default_label": label_size(40, 12, is_rotated=True),
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_p12",
            },
            {
                **tape,
                "name": "A30",
                "model_id": "A30",
                "width_px": 120,
                "width_mm": 15,
                "default_label": label_size(40, 15, is_rotated=True),
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_p12",
            },
            {
                **compact,
                "name": "M02",
                "model_id": "M02",
                "protocol_variant": "m02",
                "width_px": 384,
                "width_mm": 48,
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_m02",
            },
            {
                **compact,
                "name": "M02S (300 DPI)",
                "model_id": "M02S",
                "protocol_variant": "m02s",
                "width_px": 576,
                "width_mm": 48,
                "dpi": 300,
                "media_type": "continuous",
                "protocol_family": "phomemo_m02",
            },
            {
                **compact,
                "name": "M02X",
                "model_id": "M02X",
                "protocol_variant": "m02x",
                "width_px": 384,
                "width_mm": 48,
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_m02",
                "default_feed": 0,
            },
            {
                **compact,
                "name": "M02 Pro",
                "model_id": "M02_PRO",
                "protocol_variant": "m02_pro",
                "width_px": 576,
                "width_mm": 48,
                "dpi": 300,
                "media_type": "continuous",
                "protocol_family": "phomemo_m02",
            },
            {
                **with_feed,
                "name": "M03",
                "model_id": "M03",
                "width_px": 432,
                "width_mm": 53,
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_m",
            },
            {
                **with_feed,
                "name": "M04S / M04AS",
                "model_id": "M04S",
                "width_px": 1232,
                "width_mm": 110,
                "dpi": 300,
                "media_type": "continuous",
                "protocol_family": "phomemo_m04",
            },
            {
                **with_feed,
                "name": "M200 / M250",
                "model_id": "M200",
                "width_px": 608,
                "width_mm": 75,
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_m",
            },
            {
                **compact,
                "name": "T02",
                "model_id": "T02",
                "protocol_variant": "t02",
                "width_px": 384,
                "width_mm": 48,
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "phomemo_m",
            },
            {
                **plain,
                "name": "D30 / D35 / D50",
                "model_id": "D30",
                "width_px": 120,
                "width_mm": 15,
                "default_label": label_size(40, 12, is_rotated=True),
                "dpi": 203,
                "media_type": "pre-cut",
                "protocol_family": "phomemo_d",
            },
            {
                **plain,
                "name": "Q30 / Q30S",
                "model_id": "Q30",
                "width_px": 120,
                "width_mm": 15,
                "default_label": label_size(40, 12, is_rotated=True),
                "dpi": 203,
                "media_type": "pre-cut",
                "protocol_family": "phomemo_d",
            },
            {
                **plain,
                "name": "PM-241-BT (Shipping)",
                "model_id": "PM241",
                "width_px": 816,
                "width_mm": 102,
                "default_label": label_size(102, 152),
                "dpi": 203,
                "media_type": "continuous",
                "protocol_family": "tspl",
            },
        ]

    def get_presets(self) -> list[dict]:
        return [
            {
                "name": "Phomemo D-Series (40x12mm)",
                "media_type": "pre-cut",
                "description": "Standard D30/D35 label.",
                "width_mm": 40,
                "height_mm": 12,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo D-Series (30x15mm)",
                "media_type": "pre-cut",
                "description": "Wider D30 label.",
                "width_mm": 30,
                "height_mm": 15,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo P12/A30 tape (40x12mm)",
                "media_type": "continuous",
                "description": "Continuous 12 mm tape.",
                "width_mm": 40,
                "height_mm": 12,
                "is_rotated": True,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo M-Series (40x30mm)",
                "media_type": "continuous",
                "description": "Standard M-series label.",
                "width_mm": 40,
                "height_mm": 30,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo M-Series (50x30mm)",
                "media_type": "continuous",
                "description": "Wider M-series label.",
                "width_mm": 50,
                "height_mm": 30,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo M-Series (50x80mm)",
                "media_type": "continuous",
                "description": "Large M-series label.",
                "width_mm": 50,
                "height_mm": 80,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo Round (30mm)",
                "media_type": "continuous",
                "description": "30mm circle.",
                "width_mm": 30,
                "height_mm": 30,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo Round (50mm)",
                "media_type": "continuous",
                "description": "50mm circle.",
                "width_mm": 50,
                "height_mm": 50,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Phomemo T02 (50x50mm)",
                "media_type": "continuous",
                "description": "Standard Phomemo T02 square.",
                "width_mm": 50,
                "height_mm": 50,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
            {
                "name": "Shipping 4x6 (102x152mm)",
                "media_type": "continuous",
                "description": "Standard shipping label for PM-241.",
                "width_mm": 102,
                "height_mm": 152,
                "is_rotated": False,
                "split_mode": False,
                "border": "none",
            },
        ]

    def _model_aliases(self, model_id: str) -> tuple[str, ...]:
        mapping = {
            "P12": ("P12", "P12PRO", "P12 PRO"),
            "A30": ("A30",),
            "M02": ("M02",),
            "M02S": ("M02S",),
            "M02X": ("M02X",),
            "M02_PRO": ("M02 PRO", "M02PRO", "M02_PRO"),
            "M03": ("M03",),
            "M04S": ("M04", "M04S", "M04AS"),
            "M200": ("M200", "M250"),
            "D30": ("D30", "D35", "D50"),
            "Q30": ("Q30", "Q30S"),
            "T02": ("T02", "T02E", "Q02E", "C02E"),
            "PM241": ("PM-241", "PM241", "PM 241", "PM241BT", "PM-241-BT"),
        }
        return mapping.get(model_id, (model_id,))

    def _candidate_names(self, normalized: str) -> tuple[str, ...]:
        candidates = [normalized]
        for vendor_prefix in ("PHOMEMO ", "PHOMEMO-", "MR.IN ", "MR.IN-", "MR.IN"):
            if normalized.startswith(vendor_prefix):
                stripped = normalized[len(vendor_prefix) :].strip()
                if stripped:
                    candidates.append(stripped)
                break
        return tuple(dict.fromkeys(candidates))

    @staticmethod
    def _matches_alias(candidate: str, alias: str) -> bool:
        if candidate == alias:
            return True
        if not candidate.startswith(alias):
            return False
        next_character = candidate[len(alias)]
        return next_character in "_-" or next_character.isspace()

    def identify_device(
        self, name: str, device=None, mac: str | None = None
    ) -> dict | None:
        normalized = (name or "").strip().upper()
        if not normalized:
            return None

        candidate_names = self._candidate_names(normalized)
        scored_models: list[tuple[int, dict]] = []
        for model in self.get_supported_models():
            matched_alias_lengths = [
                len(alias)
                for alias in self._model_aliases(model["model_id"])
                if any(
                    self._matches_alias(candidate, alias)
                    for candidate in candidate_names
                )
            ]
            if matched_alias_lengths:
                scored_models.append((max(matched_alias_lengths), model))

        if not scored_models:
            return None

        longest_match = max(score for score, _model in scored_models)
        best_models = {
            model["model_id"]: model
            for score, model in scored_models
            if score == longest_match
        }
        if len(best_models) != 1:
            return None
        return next(iter(best_models.values()))

    def get_client(self, device, hardware_info: dict, profile, settings):
        return PhomemoClient(device, hardware_info, profile, settings)
