from typing import Any

from .manifest import VendorManifest


def model_key(info: dict[str, Any]) -> str:
    return f"{info['vendor']}:{info['model_id']}"


class VendorRegistry:
    _plugins: dict[str, VendorManifest] = {}

    @classmethod
    def register(cls, plugin: VendorManifest):
        cls._plugins[plugin.vendor_id] = plugin

    @classmethod
    def get_all_models(cls) -> list[dict]:
        models: list[dict] = []
        for plugin in cls._plugins.values():
            models.extend(plugin.get_supported_models())
        models.sort(
            key=lambda model: (
                str(model.get("vendor_display", "")),
                str(model.get("name", "")).lower(),
                str(model.get("model_no", model.get("model_id", ""))).lower(),
            )
        )
        return models

    @classmethod
    def get_all_presets(cls) -> list[dict]:
        presets: list[dict] = []
        for plugin in cls._plugins.values():
            presets.extend(plugin.get_presets())
        return presets

    @classmethod
    def identify_device(cls, name: str, device=None, mac: str | None = None) -> dict:
        """Say which model a Bluetooth name belongs to.

        detection_status is "recognized", "ambiguous" if several models share the name,
        or "unknown". detection_candidates lists the other models it may stand for.
        """
        generic_plugin = cls._plugins.get("generic")
        if generic_plugin is None:
            raise KeyError("Generic vendor manifest is not registered")

        matches: list[dict] = [
            info
            for vendor_id, plugin in cls._plugins.items()
            if vendor_id != "generic"
            and (info := plugin.identify_device(name, device, mac))
        ]
        shared = [*matches, *generic_plugin.find_candidates(name, device, mac)]
        # A driver for one brand knows its names better than a general list that only
        # recognises how this one begins.
        if not matches or generic_plugin.knows_name(name):
            info = generic_plugin.identify_device(name, device, mac)
            if info:
                matches.append(info)

        # Each model once, the closest first.
        candidates = list(dict.fromkeys(map(model_key, [*shared, *matches])))
        if len(matches) == 1:
            info = {**matches[0], "detection_status": "recognized"}
            candidates.remove(model_key(info))
        else:
            info = {
                **generic_plugin.get_fallback_info(),
                "detection_status": "ambiguous" if candidates else "unknown",
            }
        return {**info, "detection_candidates": candidates} if candidates else info

    @classmethod
    def get_model(cls, key: str | None) -> dict[str, Any] | None:
        """Return the model that a user chose, as "vendor:model_id"."""
        vendor_id, _, model_id = (key or "").partition(":")
        plugin = cls._plugins.get(vendor_id)
        if plugin is None:
            return None
        return next(
            (
                model
                for model in plugin.get_supported_models()
                if model["model_id"] == model_id
            ),
            None,
        )

    @classmethod
    def get_manifest(cls, vendor_id: str) -> VendorManifest:
        normalized_vendor = str(vendor_id or "generic").strip().lower()
        return cls._plugins.get(normalized_vendor, cls._plugins["generic"])
