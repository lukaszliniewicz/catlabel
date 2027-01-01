"""Printer discovery, model metadata, and profile persistence services."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any, cast

from pydantic import BaseModel, ConfigDict
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from ..core.models import PrinterProfile
from ..devices.address import same_device_address
from ..transport.bluetooth import DeviceInfo, DeviceTransport, SppBackend
from ..vendors import VendorRegistry


class ServiceError(Exception):
    """An application service failure with an HTTP-compatible status and detail."""

    def __init__(
        self, status_code: int, detail: Any, *, cause: Exception | None = None
    ):
        self.status_code = status_code
        self.detail: Any = detail
        if isinstance(detail, dict):
            detail = cast(dict[str, Any], detail).get("message", detail)
        super().__init__(str(detail))
        self.cause = cause


class PrinterProfileUpdate(BaseModel):
    """Changed settings only. Null removes the printer's own value for a setting."""

    model_config = ConfigDict(extra="forbid")
    speed: int | None = None
    energy: int | None = None
    feed_lines: int | None = None
    paper_mode: str | None = None
    paper_preset: str | None = None


# The printers of the last scan. Printing looks here before it scans again.
scanned_devices_cache: list[Any] = []


def get_supported_models() -> dict[str, Any]:
    vendor_registry: Any = VendorRegistry
    return {"models": cast(list[dict[str, Any]], vendor_registry.get_all_models())}


def get_printer_model_info(name: str) -> dict[str, Any]:
    vendor_registry: Any = VendorRegistry
    return cast(dict[str, Any], vendor_registry.identify_device(name))


def hardware_catalog_hash(*, vendor_registry: Any = VendorRegistry) -> str:
    """Hash the exact public model catalog using its canonical JSON form."""
    payload = json.dumps(
        vendor_registry.get_all_models(),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def identify_printer(
    device: Any, *, vendor_registry: Any = VendorRegistry
) -> dict[str, Any]:
    """Say which model a scanned device is.

    Its LE side is asked first, because it also advertises what tells some models
    apart. The Classic side can have another name.
    """
    info = vendor_registry.identify_device(
        device.name or "Unknown Printer", device, device.address
    )
    classic = getattr(device, "classic", None)
    if info.get("detection_status") == "unknown" and classic and classic.name:
        return vendor_registry.identify_device(classic.name, device, classic.address)
    return info


def _can_print(device: Any, hardware: dict[str, Any]) -> bool:
    """Whether the model is known, and was seen on a connection its driver can use."""
    if hardware.get("model_id") == "generic":
        return False
    needs_le = hardware.get("vendor") == "niimbot" or (
        hardware.get("vendor") == "phomemo" and not hardware.get("protocol_variant")
    )
    return not needs_le or device.transport is DeviceTransport.BLE


def scan_result_payload(
    device: Any,
    hardware: dict[str, Any] | None = None,
    *,
    vendor_registry: Any = VendorRegistry,
) -> dict[str, Any]:
    if hardware is None:
        hardware = identify_printer(device, vendor_registry=vendor_registry)
    transport = getattr(device, "transport", None)
    manufacturer_data = getattr(device, "manufacturer_data", None)
    result = {
        **hardware,
        "name": device.name or "Unknown Printer",
        "address": device.address,
        "display_address": getattr(device, "display_address", device.address),
        "paired": device.paired,
        "transport": str(getattr(transport, "value", transport) or "").lower() or None,
    }
    if manufacturer_data is not None:
        # Advertisement bytes are evidence, never raw binary in API/MCP JSON.
        result["manufacturer_data"] = {
            str(company): bytes(payload).hex()
            for company, payload in manufacturer_data.items()
        }
    return result


async def _scan(
    *, scanner: Any, cache: list[Any] | None, vendor_registry: Any
) -> tuple[list[tuple[Any, dict[str, Any]]], list[Any]]:
    """Find the printers around, each with what is known about its model."""
    try:
        devices, failures = await scanner.scan_with_failures(
            include_classic=True,
            include_ble=True,
        )
    except Exception as exc:
        raise ServiceError(
            503,
            {
                "message": "CatLabel could not scan the computer's Bluetooth adapters.",
                "stage": "scan",
                "error": str(exc) or type(exc).__name__,
                "suggestion": "Check that Bluetooth is enabled, then scan for the printer again.",
                "delivery_uncertain": False,
            },
            cause=exc,
        ) from exc

    def identify() -> list[tuple[Any, dict[str, Any]]]:
        return [
            (device, hardware)
            for device in DeviceInfo.join(devices)
            if _can_print(
                device,
                hardware := identify_printer(device, vendor_registry=vendor_registry),
            )
        ]

    printers = await asyncio.to_thread(identify)
    target_cache = scanned_devices_cache if cache is None else cache
    target_cache[:] = [device for device, _ in printers]
    return printers, failures


async def scan_printers(
    *,
    scanner: Any = SppBackend,
    cache: list[Any] | None = None,
    vendor_registry: Any = VendorRegistry,
) -> dict[str, Any]:
    printers, failures = await _scan(
        scanner=scanner, cache=cache, vendor_registry=vendor_registry
    )
    return {
        "devices": [
            scan_result_payload(device, hardware) for device, hardware in printers
        ],
        "failures": [str(failure.error) for failure in failures],
    }


async def find_printer(
    address: str,
    *,
    scanner: Any = SppBackend,
    cache: list[Any] | None = None,
    vendor_registry: Any = VendorRegistry,
) -> Any:
    """Return a printer from the last scan, or scan again if it is not there."""
    devices = scanned_devices_cache if cache is None else cache

    def match() -> Any:
        return next((item for item in devices if item.has_address(address)), None)

    known = match()
    if known is not None:
        return known
    _, failures = await _scan(
        scanner=scanner, cache=cache, vendor_registry=vendor_registry
    )
    found = match()
    if found is None:
        detail: dict[str, Any] = {
            "message": f"Printer {address} was not found during a fresh Bluetooth scan.",
            "stage": "scan",
            "suggestion": "Make sure the printer is on and in range, then scan and select it again.",
            "delivery_uncertain": False,
        }
        if failures:
            detail["error"] = "; ".join(str(failure.error) for failure in failures)
        raise ServiceError(404, detail)
    return found


def find_printer_profile(session: Session, address: str) -> PrinterProfile | None:
    """Return the saved settings of a printer, however its address is spelled."""
    profiles = [
        profile
        for profile in session.exec(select(PrinterProfile).order_by("id"))
        if same_device_address(profile.mac_address, address)
    ]
    # Older versions could save one printer under several spellings. Prefer the one
    # that a scan gives, so that every caller reads and changes the same settings.
    return next(
        (profile for profile in profiles if profile.mac_address.isupper()),
        profiles[0] if profiles else None,
    )


def get_printer_profile(mac_address: str, *, db_engine: Engine) -> PrinterProfile:
    """Return the saved settings, or unsaved defaults for a new printer."""
    with Session(db_engine) as session:
        profile = find_printer_profile(session, mac_address)
        return profile or PrinterProfile(mac_address=mac_address)


def update_printer_profile(
    mac_address: str,
    update: PrinterProfileUpdate,
    *,
    db_engine: Engine,
) -> PrinterProfile:
    from ..protocol.types import PaperMode

    with Session(db_engine) as session:
        profile = find_printer_profile(session, mac_address)
        if profile is None:
            profile = PrinterProfile(mac_address=mac_address)

        changes = update.model_dump(exclude_unset=True)
        if changes.get("paper_mode") == "":
            changes["paper_mode"] = None
        if changes.get("paper_mode") is not None:
            try:
                changes["paper_mode"] = PaperMode(changes["paper_mode"]).value
            except ValueError as exc:
                raise ServiceError(400, "Unsupported paper mode", cause=exc) from exc
        if "paper_mode" in changes:
            # Another type of paper cannot keep the exact paper chosen before.
            changes.setdefault("paper_preset", None)
        for name, value in changes.items():
            setattr(profile, name, value)

        session.add(profile)
        session.commit()
        session.refresh(profile)
        return profile
