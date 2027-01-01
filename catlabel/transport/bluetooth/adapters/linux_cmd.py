from __future__ import annotations

import shutil
import subprocess

from ..types import DeviceInfo, DeviceTransport


class LinuxCommandTools:
    def scan_devices(self, timeout: float) -> tuple[list[DeviceInfo], set[str] | None]:
        if not self._has_bluetoothctl():
            raise RuntimeError("bluetoothctl not found")
        timeout_s = max(1, int(timeout))
        self._run_bluetoothctl(
            ["--timeout", str(timeout_s), "scan", "on"], timeout=timeout_s + 2
        )
        devices_output = self._run_bluetoothctl(["devices"])
        if devices_output is None:
            raise RuntimeError("The computer's Bluetooth service is not responding.")
        paired_output = self._run_bluetoothctl(["devices", "Paired"])
        if paired_output is None:  # Older versions have a command of its own.
            paired_output = self._run_bluetoothctl(["paired-devices"])
        paired_addresses = self._parse_paired_addresses(paired_output or "")
        derived_paired = set() if paired_output is None else None
        devices = []
        for line in devices_output.splitlines():
            line = line.strip()
            if not line.startswith("Device "):
                continue
            parts = line.split(" ", 2)
            if len(parts) < 2:
                continue
            address = parts[1]
            normalized = self._normalize_address(address)
            name = parts[2] if len(parts) > 2 else ""
            if paired_output is not None:
                paired = normalized in paired_addresses
            else:
                paired = self._bluetoothctl_is_paired(normalized)
                if paired and derived_paired is not None:
                    derived_paired.add(normalized)
            devices.append(
                DeviceInfo(
                    name=name,
                    address=address,
                    paired=paired,
                    transport=DeviceTransport.CLASSIC,
                )
            )
        return DeviceInfo.dedupe(devices), paired_addresses or derived_paired or None

    def resolve_rfcomm_channels(self, address: str) -> list[int]:
        if not shutil.which("sdptool"):
            return []
        try:
            result = subprocess.run(
                ["sdptool", "browse", address],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                text=True,
                timeout=10,
            )
        except Exception:
            return []
        output = result.stdout or ""
        channel = None
        seen_serial = False
        for raw in output.splitlines():
            line = raw.strip()
            if line.startswith("Service Name:"):
                name = line.split(":", 1)[-1].strip().lower()
                seen_serial = any(key in name for key in ("serial", "spp", "printer"))
            elif line.startswith("Channel:"):
                try:
                    value = int(line.split(":", 1)[-1].strip())
                except ValueError:
                    value = None
                if value is None:
                    continue
                if seen_serial:
                    return [value]
                if channel is None:
                    channel = value
                seen_serial = False
            elif not line:
                seen_serial = False
        if channel is None:
            return []
        return [channel]

    def ensure_paired(self, address: str) -> None:
        if not self._has_bluetoothctl():
            return
        if self._bluetoothctl_is_paired(address):
            return
        self._bluetoothctl_pair(address)
        self._bluetoothctl_trust(address)
        if not self._bluetoothctl_is_paired(address):
            raise RuntimeError("pairing did not complete")

    @staticmethod
    def _has_bluetoothctl() -> bool:
        return bool(shutil.which("bluetoothctl"))

    @staticmethod
    def _run_bluetoothctl(args: list[str], timeout: float = 5.0) -> str | None:
        """Return the output, or None if the command failed or did not finish."""
        if not shutil.which("bluetoothctl"):
            return None
        try:
            result = subprocess.run(
                ["bluetoothctl"] + args,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                text=True,
                timeout=timeout,
            )
        except Exception:
            return None
        return (result.stdout or "") if result.returncode == 0 else None

    @staticmethod
    def _normalize_address(address: str) -> str:
        return address.strip().replace("-", ":").upper()

    def _parse_paired_addresses(self, output: str) -> set[str]:
        addresses: set[str] = set()
        for raw in output.splitlines():
            line = raw.strip()
            if not line.startswith("Device "):
                continue
            parts = line.split(" ", 2)
            if len(parts) > 1:
                addresses.add(self._normalize_address(parts[1]))
        return addresses

    def _bluetoothctl_is_paired(self, address: str) -> bool:
        output = self._run_bluetoothctl(["info", address], timeout=5)
        if not output:
            return False
        for line in output.splitlines():
            line = line.strip().lower()
            if line.startswith("paired:"):
                return line.split(":", 1)[-1].strip() == "yes"
        return False

    def _bluetoothctl_pair(self, address: str, timeout: float = 15.0) -> None:
        if not self._has_bluetoothctl():
            return
        result = subprocess.run(
            ["bluetoothctl", "pair", address],
            capture_output=True,
            check=False,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            msg = (result.stderr or result.stdout or "").strip()
            raise RuntimeError(msg or "pairing failed")

    def _bluetoothctl_trust(self, address: str) -> None:
        self._run_bluetoothctl(["trust", address], timeout=5)
