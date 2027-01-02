from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from enum import Enum, StrEnum
from typing import Any

from ...devices import BleTransportProfile
from ...devices.address import is_mac_address, same_device_address

SocketLike = Any


class DeviceTransport(StrEnum):
    CLASSIC = "classic"
    BLE = "ble"

    def __str__(self) -> str:
        return Enum.__str__(self)

    def __format__(self, format_spec: str) -> str:
        return Enum.__format__(self, format_spec)


@dataclass(frozen=True)
class DeviceInfo:
    name: str
    address: str
    paired: bool | None = None
    transport: DeviceTransport = DeviceTransport.CLASSIC
    ble_profile: BleTransportProfile | None = None
    manufacturer_data: Mapping[int, bytes] | None = None
    # The Classic side of a printer that also has Bluetooth LE.
    classic: DeviceInfo | None = None

    def __post_init__(self) -> None:
        if self.manufacturer_data is not None:
            object.__setattr__(
                self,
                "manufacturer_data",
                {key: bytes(value) for key, value in self.manufacturer_data.items()},
            )

    def merge(self, other: DeviceInfo) -> DeviceInfo:
        if self.address != other.address or self.transport != other.transport:
            raise ValueError(
                "Cannot merge devices with different addresses or transports"
            )
        if self.name and other.name:
            name = self.name if len(self.name) >= len(other.name) else other.name
        else:
            name = self.name or other.name
        if self.paired is True or other.paired is True:
            paired = True
        elif self.paired is False or other.paired is False:
            paired = False
        else:
            paired = None
        ble_profile = self.ble_profile or other.ble_profile
        return DeviceInfo(
            name=name,
            address=self.address,
            paired=paired,
            transport=self.transport,
            ble_profile=ble_profile,
            manufacturer_data=(
                other.manufacturer_data
                if other.manufacturer_data is not None
                else self.manufacturer_data
            ),
        )

    @staticmethod
    def dedupe(devices: list[DeviceInfo]) -> list[DeviceInfo]:
        by_addr: dict[tuple[str, DeviceTransport], DeviceInfo] = {}
        for device in devices:
            key = (device.address, device.transport)
            existing = by_addr.get(key)
            if existing is None:
                by_addr[key] = device
            else:
                by_addr[key] = existing.merge(device)
        results = list(by_addr.values())
        results.sort(
            key=lambda item: (item.name or "", item.address, item.transport.value)
        )
        return results

    @staticmethod
    def join(devices: Sequence[DeviceInfo]) -> list[DeviceInfo]:
        """Return each printer once, though a scan finds both of its Bluetooth sides.

        They share an address. macOS hides the address of LE devices, so there the
        name has to do, provided that only one device of each kind has it.
        """
        classic = [d for d in devices if d.transport is DeviceTransport.CLASSIC]
        names = Counter((d.transport, d.name.strip()) for d in devices)

        def are_one(le: DeviceInfo, other: DeviceInfo) -> bool:
            if is_mac_address(le.address):
                return same_device_address(le.address, other.address)
            name = le.name.strip()
            return (
                bool(name)
                and name == other.name.strip()
                and names[le.transport, name] == names[other.transport, name] == 1
            )

        joined: list[DeviceInfo] = []
        for device in devices:
            if device.transport is DeviceTransport.BLE:
                other = next((d for d in classic if are_one(device, d)), None)
                if other is not None:
                    classic.remove(other)
                    # One side can lack the name. Linux then shows the address instead.
                    has_name = device.name.strip() and not is_mac_address(device.name)
                    name = device.name if has_name else other.name
                    # Only the Classic side has to be paired.
                    device = replace(
                        device, name=name, paired=other.paired, classic=other
                    )
                joined.append(device)
        return sorted(
            [*joined, *classic], key=lambda item: (item.name or "", item.address)
        )

    @property
    def addresses(self) -> list[str]:
        """Return the address that a scan gives, then the one of the Classic side."""
        if self.classic is None or self.address == self.classic.address:
            return [self.address]
        return [self.address, self.classic.address]

    def has_address(self, address: str) -> bool:
        return same_device_address(self.address, address) or (
            self.classic is not None and self.classic.has_address(address)
        )

    def connections(self, order: Sequence[DeviceTransport]) -> list[DeviceInfo]:
        """Return the ways to connect to this printer, in the given order.

        A scan can miss one side, and some systems list LE printers as Classic ones.
        So at a real address the other side is worth a try as well. Classic only if it
        comes first, because it also pairs the printer with the computer.
        """
        seen = {item.transport: item for item in (self, self.classic) if item}
        found: list[DeviceInfo] = []
        for transport in order:
            if transport in seen:
                found.append(replace(seen[transport], classic=None))
            elif is_mac_address(self.address) and (
                transport is DeviceTransport.BLE or transport is order[0]
            ):
                found.append(DeviceInfo(self.name, self.address, transport=transport))
        return found


@dataclass(frozen=True)
class ScanFailure:
    transport: DeviceTransport
    error: Exception
