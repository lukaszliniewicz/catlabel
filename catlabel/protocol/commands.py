from __future__ import annotations

from .family import ProtocolFamily
from .packet import make_packet


def blackening_cmd(level: int, protocol_family: ProtocolFamily | str) -> bytes:
    """Build the blackening (density) command packet."""
    level = max(1, min(5, level))
    payload = bytes([0x30 + level])
    return make_packet(0xA4, payload, protocol_family)


def energy_cmd(energy: int, protocol_family: ProtocolFamily | str) -> bytes:
    """Build the energy command packet (empty if energy <= 0)."""
    if energy <= 0:
        return b""
    payload = energy.to_bytes(2, "little", signed=False)
    return make_packet(0xAF, payload, protocol_family)


def print_mode_cmd(is_text: bool, protocol_family: ProtocolFamily | str) -> bytes:
    """Build the print mode command packet (text vs image)."""
    payload = bytes([1 if is_text else 0])
    return make_packet(0xBE, payload, protocol_family)


def motor_speed_cmd(speed: int, protocol_family: ProtocolFamily | str) -> bytes:
    """Build the motor speed command packet."""
    payload = bytes([speed & 0xFF])
    return make_packet(0xBD, payload, protocol_family)


def feed_cmd(dots: int, protocol_family: ProtocolFamily | str) -> bytes:
    """Feed paper by a specific number of dots."""
    if dots <= 0:
        return b""
    return make_packet(0xA1, dots.to_bytes(2, "little", signed=False), protocol_family)


def paper_cmd(dpi: int, protocol_family: ProtocolFamily | str) -> bytes:
    """Feed paper by 6 mm."""
    return feed_cmd(72 if dpi == 300 else 48, protocol_family)


def dev_state_cmd(protocol_family: ProtocolFamily | str) -> bytes:
    """Build the device state query command packet."""
    return make_packet(0xA3, bytes([0x00]), protocol_family)
