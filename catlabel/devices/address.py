"""Compare Bluetooth addresses, which systems and people spell in several ways."""

import re

_COLON_MAC_PATTERN = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\Z")
_HYPHEN_MAC_PATTERN = re.compile(r"(?:[0-9a-f]{2}-){5}[0-9a-f]{2}\Z")
_COMPACT_MAC_PATTERN = re.compile(r"[0-9a-f]{12}\Z")


def canonical_device_address(address: str) -> str:
    """Normalize MAC spellings while retaining opaque platform identifiers."""
    normalized = address.strip().casefold()
    if not normalized:
        raise ValueError("device address must not be empty")

    if _COLON_MAC_PATTERN.fullmatch(normalized) or _HYPHEN_MAC_PATTERN.fullmatch(
        normalized
    ):
        return normalized.replace(":", "").replace("-", "")
    return normalized


def same_device_address(left: str, right: str) -> bool:
    try:
        return canonical_device_address(left) == canonical_device_address(right)
    except ValueError:
        return False


def is_mac_address(address: str) -> bool:
    """Whether this is a real address. macOS gives BLE devices an identifier instead."""
    return bool(
        address.strip()
        and _COMPACT_MAC_PATTERN.fullmatch(canonical_device_address(address))
    )
