"""Printer discovery, model metadata, and profile persistence services."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.engine import Engine
from sqlmodel import Session, select

from ..core.models import PrinterProfile
from ..devices.address import is_mac_address, same_device_address
from ..transport.bluetooth import DeviceInfo, DeviceTransport, SppBackend
from ..vendors import VendorRegistry
from ..vendors.registry import model_key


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
    chosen_model: str | None = Field(
        default=None,
        description=(
            'The model the user says this printer is, as "vendor:model_id". '
            "Null goes by the printer's name again."
        ),
    )


# The devices of the last scan. Printing looks here before it scans again.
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
    device: Any,
    chosen_model: str | None = None,
    *,
    vendor_registry: Any = VendorRegistry,
) -> dict[str, Any]:
    """Say which model a scanned device is. What the user chose comes first.

    Its detection_candidates are then all the models that its name may stand for.

    Its LE side is asked next, because it also advertises what tells some models
    apart. The Classic side can have another name.
    """
    info = vendor_registry.identify_device(
        device.name or "Unknown Printer", device, device.address
    )
    classic = getattr(device, "classic", None)
    if info.get("detection_status") == "unknown" and classic and classic.name:
        info = vendor_registry.identify_device(classic.name, device, classic.address)
    chosen = vendor_registry.get_model(chosen_model) if chosen_model else None
    if chosen is None:
        return info
    by_name = [model_key(info), *info.get("detection_candidates", ())]
    if info.get("detection_status") != "recognized":
        by_name = by_name[1:]
    return {
        **chosen,
        "detection_status": "chosen",
        **({"detection_candidates": by_name} if by_name else {}),
    }


def _is_reachable(device: Any, hardware: dict[str, Any]) -> bool:
    """Whether the printer was seen on a connection that its driver can use."""
    if hardware.get("detection_status") == "chosen":
        return True
    needs_le = hardware.get("vendor") == "niimbot" or (
        hardware.get("vendor") == "phomemo" and not hardware.get("protocol_variant")
    )
    return not needs_le or device.transport is DeviceTransport.BLE


def scan_result_payload(device: Any, hardware: dict[str, Any]) -> dict[str, Any]:
    transport = getattr(device, "transport", None)
    manufacturer_data = getattr(device, "manufacturer_data", None)
    result = {
        **hardware,
        **({"model_name": hardware["name"]} if "name" in hardware else {}),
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
    *, scanner: Any, cache: list[Any] | None
) -> tuple[list[Any], list[str]]:
    """Return the named devices around, and what stopped part of the scan."""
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
    found = [
        device
        for device in DeviceInfo.join(devices)
        # Linux shows the address of a device that has no name.
        if device.name.strip() and not is_mac_address(device.name)
    ]
    target_cache = scanned_devices_cache if cache is None else cache
    target_cache[:] = found
    return found, [str(failure.error) for failure in failures]


async def scan_printers(
    *,
    db_engine: Engine,
    scanner: Any = SppBackend,
    cache: list[Any] | None = None,
    vendor_registry: Any = VendorRegistry,
) -> dict[str, Any]:
    """Return the printers around, and the other devices that could be one.

    "unrecognized" has the devices of an unknown model. Those whose name several
    models share come first, with the models as detection_candidates.
    """
    # Another scan can replace the cache while this one is being described.
    found, failures = await _scan(scanner=scanner, cache=cache)

    def describe() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        with Session(db_engine) as session:
            profiles = [find_printer_profile(session, *d.addresses) for d in found]
            chosen = [profile and profile.chosen_model for profile in profiles]
        printers: list[dict[str, Any]] = []
        unrecognized: list[dict[str, Any]] = []
        for device, model in zip(found, chosen, strict=True):
            hardware = identify_printer(device, model, vendor_registry=vendor_registry)
            if hardware.get("model_id") == "generic":
                known = ("detection_status", "detection_candidates")
                hardware = {key: hardware[key] for key in known if key in hardware}
                unrecognized.append(scan_result_payload(device, hardware))
            elif _is_reachable(device, hardware):
                printers.append(scan_result_payload(device, hardware))
        unrecognized.sort(key=lambda item: "detection_candidates" not in item)
        return printers, unrecognized

    printers, unrecognized = await asyncio.to_thread(describe)
    return {"devices": printers, "unrecognized": unrecognized, "failures": failures}


def _match(devices: list[Any], address: str) -> Any:
    return next((item for item in devices if item.has_address(address)), None)


def printer_addresses(address: str, *, cache: list[Any] | None = None) -> list[str]:
    """Return the addresses of a printer, the one that a scan gives first.

    macOS shows the two Bluetooth sides of a printer under different addresses. Only
    the last scan can tell that they belong together.
    """
    device = _match(scanned_devices_cache if cache is None else cache, address)
    return [address] if device is None else device.addresses


async def find_printer(
    address: str, *, scanner: Any = SppBackend, cache: list[Any] | None = None
) -> Any:
    """Return a device from the last scan, or scan again if it is not there."""
    known = _match(scanned_devices_cache if cache is None else cache, address)
    if known is not None:
        return known
    devices, failures = await _scan(scanner=scanner, cache=cache)
    found = _match(devices, address)
    if found is None:
        detail: dict[str, Any] = {
            "message": f"Printer {address} was not found during a fresh Bluetooth scan.",
            "stage": "scan",
            "suggestion": "Make sure the printer is on and in range, then scan and select it again.",
            "delivery_uncertain": False,
        }
        if failures:
            detail["error"] = "; ".join(failures)
        raise ServiceError(404, detail)
    return found


def find_printer_profile(session: Session, *addresses: str) -> PrinterProfile | None:
    """Return the saved settings of a printer, however its address is spelled.

    Of several addresses, the first one with settings counts.
    """
    saved = session.exec(select(PrinterProfile).order_by("id")).all()
    for address in addresses:
        profiles = [
            profile
            for profile in saved
            if same_device_address(profile.mac_address, address)
        ]
        if profiles:
            # Older versions could save one printer under several spellings. Prefer
            # the one that a scan gives, so that every caller reads and changes the
            # same settings.
            return next((p for p in profiles if p.mac_address.isupper()), profiles[0])
    return None


def get_printer_profile(mac_address: str, *, db_engine: Engine) -> PrinterProfile:
    """Return the saved settings, or unsaved defaults for a new printer."""
    with Session(db_engine) as session:
        profile = find_printer_profile(session, *printer_addresses(mac_address))
        return profile or PrinterProfile(mac_address=mac_address)


def update_printer_profile(
    mac_address: str,
    update: PrinterProfileUpdate,
    *,
    db_engine: Engine,
) -> PrinterProfile:
    from ..protocol.types import PaperMode

    with Session(db_engine) as session:
        profile = find_printer_profile(session, *printer_addresses(mac_address))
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
        if changes.get("chosen_model") == "":
            changes["chosen_model"] = None
        chosen = changes.get("chosen_model")
        if chosen is not None and VendorRegistry.get_model(chosen) is None:
            raise ServiceError(400, "CatLabel has no such printer model")
        if changes.get("chosen_model", profile.chosen_model) != profile.chosen_model:
            # Settings of one model mean something else on another.
            for name in ("speed", "energy", "feed_lines", "paper_mode", "paper_preset"):
                changes.setdefault(name, None)
        for name, value in changes.items():
            setattr(profile, name, value)

        session.add(profile)
        session.commit()
        session.refresh(profile)
        return profile
