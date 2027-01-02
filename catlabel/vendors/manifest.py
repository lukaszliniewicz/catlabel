from abc import ABC, abstractmethod

from .base import BasePrinterClient


def label_size(width_mm: int, height_mm: int, *, is_rotated: bool = False) -> dict:
    """Describe the label that a model starts with.

    A rotated label reads along the roll, so its height spans the print head.
    """
    return {"width_mm": width_mm, "height_mm": height_mm, "is_rotated": is_rotated}


class VendorManifest(ABC):
    @property
    @abstractmethod
    def vendor_id(self) -> str: ...

    @property
    @abstractmethod
    def display_name(self) -> str: ...

    @abstractmethod
    def get_supported_models(self) -> list[dict]:
        """Returns hardware_info dictionaries for manual setup.

        width_px is the print head. Pre-cut labels may be wider: label_width_px is the
        widest one, and its margins beside the head stay blank.
        """
        raise NotImplementedError

    @abstractmethod
    def get_presets(self) -> list[dict]:
        """Returns the default presets specific to this vendor."""
        raise NotImplementedError

    @abstractmethod
    def identify_device(
        self,
        name: str,
        device=None,
        mac: str | None = None,
    ) -> dict | None:
        """Returns a hardware_info dictionary if this vendor claims the device."""
        raise NotImplementedError

    def find_candidates(
        self, name: str, device=None, mac: str | None = None
    ) -> list[dict]:
        """Returns every model that the name may stand for, the closest first."""
        info = self.identify_device(name, device, mac)
        return [info] if info else []

    def knows_name(self, name: str) -> bool:
        """Whether an identified name is listed as it is, not only how it begins."""
        return True

    def get_fallback_info(self) -> dict:
        """Only a manifest registered as the generic fallback must implement this."""
        raise NotImplementedError(f"{self.vendor_id} has no generic fallback")

    @abstractmethod
    def get_client(
        self, device, hardware_info: dict, profile, settings
    ) -> BasePrinterClient:
        """Returns the instantiated printer client for this vendor."""
        raise NotImplementedError
