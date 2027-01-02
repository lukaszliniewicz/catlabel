"""Bluetooth Low Energy adapter using bleak for BLE communication.

The adapter keeps connection lifecycle in `_BleakSocket` and delegates endpoint
binding plus byte-transfer policy to `_BleakTransportSession`.
"""

from __future__ import annotations

import asyncio
import logging
import math
import sys
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from typing import Any, TypeVar

from .... import reporting
from ....core.async_operations import await_operation
from ....devices import BleTransportProfile, get_ble_transport_profile
from ..bleak_lifecycle import _BleakLifecycle, _chain_cleanup_error
from ..constants import IS_MACOS
from ..types import DeviceInfo, DeviceTransport, SocketLike
from .base import _BleBluetoothAdapter
from .bleak_adapter_endpoint_resolver import _BleWriteEndpointResolver, _WriteSelection
from .bleak_adapter_transport import _BleakTransportSession

_T = TypeVar("_T")
_FIND_TIMEOUT_SEC = 5.0


def _missing_bleak_error() -> RuntimeError:
    return RuntimeError(
        "bleak is required for BLE Bluetooth support. Install it with: pip install bleak"
    )


def _close_bleak_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Release the BlueZ subscription while its private loop can still run."""
    # Bleak 3.0.2 only reaps closed loops when it creates another manager.
    # Look up the existing manager without loading BlueZ or opening a new bus.
    bluez = sys.modules.get("bleak.backends.bluezdbus.manager")
    managers = getattr(bluez, "_global_instances", None)
    try:
        if managers is not None:
            manager = managers.get(loop)
            bus = getattr(manager, "_bus", None)
            if bus is not None:
                bus.disconnect()
                loop.run_until_complete(
                    asyncio.wait_for(bus.wait_for_disconnect(), timeout=1.0)
                )
            managers.pop(loop, None)
    except Exception:
        # Leave the entry for Bleak's own cleanup and preserve any scan error.
        logging.getLogger(__name__).debug("BlueZ bus cleanup failed", exc_info=True)
    finally:
        loop.close()


class _BleakSocket:
    """Socket-like wrapper around a bleak BLE client.

    It owns connection setup/teardown and uses `_BleakTransportSession` for
    characteristic selection, byte routing, and notification delivery.
    """

    def __init__(
        self,
        pairing_hint: bool | None = None,
        ble_profile: BleTransportProfile | None = None,
        reporter: reporting.Reporter = reporting.DUMMY_REPORTER,
        device_cache: dict[str, Any] | None = None,
    ) -> None:
        self._client: Any = None
        self._address: str | None = None
        self._connected = False
        self._loop: asyncio.AbstractEventLoop | None = None
        self._mtu_size = 180
        self._timeout = 30.0
        self._cleanup_timeout = 5.0
        self._closing = False
        self._physical_disconnected = False
        self._link_ended: str | None = None
        self._running: asyncio.Task[Any] | None = None
        self._lifecycle = _BleakLifecycle()
        self._pairing_hint = pairing_hint is True and not IS_MACOS
        self._ble_profile = ble_profile or get_ble_transport_profile(None)
        self._reporter = reporter
        self._device_cache = device_cache if device_cache is not None else {}
        self._write_resolver = _BleWriteEndpointResolver(reporter=self._reporter)
        self._transport = _BleakTransportSession(
            transport_profile=self._ble_profile,
            write_resolver=self._write_resolver,
            reporter=self._reporter,
        )
        self._transport._lifecycle = self._lifecycle

    def settimeout(self, timeout: float) -> None:
        """Store the timeout used by async BLE operations."""
        self._timeout = timeout

    @property
    def _flow_can_write(self) -> bool:
        return self._transport.flow_can_write

    @_flow_can_write.setter
    def _flow_can_write(self, value: bool) -> None:
        self._transport.flow_can_write = value

    @property
    def _notify_started(self) -> bool:
        return self._transport.notify_started

    @_notify_started.setter
    def _notify_started(self, value: bool) -> None:
        self._transport.notify_started = value

    def _run(self, operation: Coroutine[Any, Any, _T]) -> _T:
        """Run one operation on the private loop, for as long as the link lasts."""
        if self._loop is None:
            operation.close()
            raise RuntimeError("Event loop not initialized")
        return self._loop.run_until_complete(self._while_linked(operation))

    async def _while_linked(self, operation: Coroutine[Any, Any, _T]) -> _T:
        if self._link_ended is not None:
            operation.close()
            raise ConnectionError(self._link_ended)
        self._running = asyncio.current_task()
        try:
            return await operation
        except (Exception, asyncio.CancelledError) as exc:
            if self._link_ended is None:
                raise
            raise ConnectionError(self._link_ended) from exc
        finally:
            self._running = None

    def _end_link(self, reason: str) -> None:
        """Stop the operation in progress. Call this on the private loop."""
        if self._link_ended is None:
            self._link_ended = reason
        if self._running is not None:
            self._running.cancel()

    def _handle_disconnected(self, client: Any) -> None:
        if client is self._client and self._connected:
            self._end_link("The Bluetooth connection to the printer was lost.")

    def interrupt(self) -> None:
        """End the operation that another thread is running, so the link can close."""
        loop = self._loop
        if loop is not None:
            with suppress(RuntimeError):  # The loop may have closed meanwhile.
                loop.call_soon_threadsafe(
                    self._end_link, "The Bluetooth connection was closed."
                )

    def hold(self, seconds: float) -> None:
        """Keep the link open, and raise if it ends early."""
        self._run(self._transport.hold(seconds))

    def connect(self, address_channel: tuple[str, int]) -> None:
        """Connect to the BLE device and prepare family-specific endpoints."""
        address, _ = address_channel
        if self._loop is not None or self._client is not None:
            self.close()
        self._address = address
        self._closing = False
        self._physical_disconnected = False
        self._link_ended = None
        previous_loop = None

        try:
            try:
                previous_loop = asyncio.get_event_loop()
            except RuntimeError:
                previous_loop = None
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._run(
                self._lifecycle.run(
                    "setup",
                    lambda: self._connect_async(address),
                    deadline=self._loop.time() + self._timeout,
                )
            )
        except BaseException as setup_error:
            try:
                self.close()
            except BaseException as cleanup_error:
                _chain_cleanup_error(setup_error, cleanup_error)
            raise
        finally:
            with suppress(BaseException):
                asyncio.set_event_loop(previous_loop)

    async def _connect_async(self, address: str) -> None:
        """Create the client, connect it and bind writable characteristics."""
        try:
            await self._lifecycle.run(
                "setup-body",
                lambda: self._setup_async(address),
                deadline=asyncio.get_running_loop().time() + self._timeout,
            )
        except BaseException:
            self._closing = True
            self._connected = False
            raise

    async def _setup_async(self, address: str) -> None:
        is_remembered = not IS_MACOS and address.upper() in self._device_cache
        try:
            await self._open_client(address)
        except Exception as exc:
            if not is_remembered:
                raise
            # Linux forgets a printer soon after a scan, so look for it again.
            self._reporter.debug(short="BLE", detail=f"Looking again: {exc}")
            self._device_cache.pop(address.upper(), None)
            self._check_setup_active()
            await self._open_client(address)
        await self._prepare_client(address)

    async def _open_client(self, address: str) -> None:
        try:
            from bleak import BleakClient
        except ImportError as exc:
            raise _missing_bleak_error() from exc

        target = await self._resolve_client_target(address)
        self._check_setup_active()
        self._client = BleakClient(
            target, disconnected_callback=self._handle_disconnected
        )

        try:
            await self._client.connect()
            self._physical_disconnected = False
            self._check_setup_active()
            self._connected = True
        except Exception as exc:
            detail = str(exc).strip() or repr(exc) or exc.__class__.__name__
            raise RuntimeError(
                f"Failed to connect to BLE device {address}: {detail}"
            ) from exc

    async def _prepare_client(self, address: str) -> None:
        if self._pairing_hint:
            await self._pair_if_supported()
            self._check_setup_active()

        selection = await self._find_write_characteristic()
        self._check_setup_active()
        if not selection:
            raise RuntimeError(
                f"Could not find a writable GATT characteristic on device {address}. "
                "The device may not support BLE printing, or uses unknown UUIDs."
            )

        verified_payload = await self._acquire_bluez_mtu_payload()
        self._check_setup_active()
        try:
            reported_mtu = getattr(self._client, "mtu_size", None)
        except Exception as exc:
            self._reporter.debug(
                short="BLE",
                detail=f"Could not read the reported MTU; using fallback payload: {exc}",
            )
        else:
            if isinstance(reported_mtu, int) and reported_mtu:
                self._mtu_size = min(reported_mtu - 3, 512)

        self._transport.apply_write_selection(selection)
        self._transport.configure_endpoints(
            getattr(self._client, "services", None) or []
        )
        await self._transport.start_notify_if_available(
            self._client, self._handle_notification
        )
        self._check_setup_active()
        await self._transport.initialize_connection(
            self._client,
            mtu_size=self._mtu_size,
            timeout=self._timeout,
            verified_payload=verified_payload,
        )
        self._check_setup_active()

    def _check_setup_active(self) -> None:
        if self._closing:
            raise RuntimeError("BLE connection was closed during setup")

    async def _acquire_bluez_mtu_payload(self) -> int | None:
        """Best-effort acquire and validate the Linux BlueZ negotiated MTU."""
        if not self._ble_profile.acquire_bluez_mtu or sys.platform != "linux":
            return None
        client = self._client
        if client is None:
            return None
        backend = getattr(client, "_backend", None)
        backend_module = getattr(type(backend), "__module__", "")
        if backend_module != "bleak.backends.bluezdbus.client" and not str(
            backend_module
        ).startswith("bleak.backends.bluezdbus."):
            return None

        try:
            acquire_mtu = getattr(backend, "_acquire_mtu", None)
        except Exception as exc:
            self._reporter.warning(
                short="BLE MTU negotiation unavailable",
                detail=f"Could not inspect the BlueZ MTU method: {exc}",
            )
            return None
        if not callable(acquire_mtu):
            self._reporter.debug(
                short="BLE",
                detail="BlueZ MTU negotiation method is unavailable; using reported MTU",
            )
            return None

        timeout = min(self._timeout, 5.0)
        if not math.isfinite(timeout) or timeout <= 0:
            self._reporter.debug(
                short="BLE",
                detail="BlueZ MTU negotiation skipped because its timeout is not positive",
            )
            return None
        try:
            await self._lifecycle.run(
                "acquire-mtu",
                lambda: await_operation(acquire_mtu(), operation="acquire_mtu"),
                deadline=asyncio.get_running_loop().time() + timeout,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._reporter.warning(
                short="BLE MTU negotiation failed",
                detail=f"Using the reported MTU after BlueZ negotiation failed: {exc}",
            )
            return None

        try:
            mtu_size = getattr(client, "mtu_size", None)
        except Exception as exc:
            self._reporter.warning(
                short="BLE MTU negotiation failed",
                detail=f"Could not read the negotiated MTU; using reported MTU: {exc}",
            )
            return None
        if not isinstance(mtu_size, int) or not 24 <= mtu_size <= 517:
            self._reporter.warning(
                short="BLE MTU negotiation failed",
                detail=(
                    "BlueZ returned an invalid negotiated MTU; "
                    f"using reported MTU (value: {mtu_size!r})"
                ),
            )
            return None
        self._reporter.debug(
            short="BLE",
            detail=f"Verified BlueZ MTU {mtu_size}; payload={min(mtu_size - 3, 512)}",
        )
        return min(mtu_size - 3, 512)

    async def _resolve_client_target(self, address: str) -> Any:
        """Return the address or discovered device object passed to BleakClient."""
        # On macOS, reuse of a cached BLEDevice from a previous scan loop can
        # fail with "Future attached to a different loop". Pass the CoreBluetooth
        # address string directly instead.
        if IS_MACOS:
            return address
        cached = self._device_cache.get(address.upper())
        if cached is not None:
            return cached

        try:
            from bleak import BleakScanner
        except ImportError as exc:
            raise _missing_bleak_error() from exc

        wanted = address.upper()

        def is_wanted(device: Any, advertisement: Any) -> bool:
            name = getattr(advertisement, "local_name", None) or device.name or ""
            return device.address.upper() == wanted or wanted in name.upper()

        device = await BleakScanner.find_device_by_filter(
            is_wanted, timeout=_FIND_TIMEOUT_SEC
        )
        if device is None:
            return address
        self._device_cache[wanted] = device
        return device

    async def _find_write_characteristic(self) -> _WriteSelection | None:
        """Resolve the primary writable characteristic for this connection."""
        if not self._client or not self._connected:
            return None
        return self._write_resolver.resolve(
            self._client.services,
            profile=self._ble_profile,
        )

    def send(self, data: bytes) -> int:
        return self.send_payload(data)

    def send_payload(self, data: bytes) -> int:
        """Send one payload using the active BLE transport session."""
        if not self._connected or not self._client:
            raise RuntimeError("Not connected to BLE device")
        try:
            self._run(self._send_async(data))
            return len(data)
        except ConnectionError:
            raise
        except Exception as exc:
            bindings = self._transport.bindings
            detail = (
                f"service={bindings.write_service_uuid} char={bindings.write_char_uuid}"
            )
            raise RuntimeError(f"BLE write failed ({detail}): {exc}") from exc

    def sendall(self, data: bytes) -> None:
        """Compatibility alias matching socket-style APIs."""
        self.send_payload(data)

    def attach_runtime_controller(
        self,
        runtime_controller,
        *,
        timeout: float = 1.0,
    ) -> None:
        if not self._connected or not self._client:
            raise RuntimeError("Not connected to BLE device")
        self._run(
            self._transport.attach_runtime_controller(
                runtime_controller,
                mtu_size=self._mtu_size,
                timeout=timeout,
            )
        )

    def can_send_control_packet(self) -> bool:
        return bool(
            self._connected
            and self._client
            and self._transport.can_send_control_packet()
        )

    def send_control_packet(
        self,
        packet: bytes,
        *,
        timeout: float = 1.0,
    ) -> bool:
        if not self.can_send_control_packet():
            return False
        return bool(
            self._run(self._transport.send_control_packet(packet, timeout=timeout))
        )

    def can_send_bulk_payload(self) -> bool:
        return bool(
            self._connected and self._client and self._transport.can_send_bulk_payload()
        )

    def send_bulk_payload(
        self,
        data: bytes,
        *,
        timeout: float = 1.0,
    ) -> bool:
        if not self.can_send_bulk_payload():
            return False
        return bool(self._run(self._transport.send_bulk_payload(data, timeout=timeout)))

    def can_query_control_packet(self) -> bool:
        return bool(
            self._connected
            and self._client
            and self._transport.can_query_control_packet()
        )

    def query_control_packet(
        self,
        packet: bytes,
        *,
        timeout: float = 1.0,
        reply_complete: Callable[[bytes], bool] | None = None,
    ) -> bytes | None:
        if not self.can_query_control_packet():
            return None
        return self._run(
            self._transport.query_control_packet(
                packet,
                timeout=timeout,
                reply_complete=reply_complete,
            )
        )

    def can_wait_for_notification(self) -> bool:
        return bool(
            self._connected
            and self._client
            and self._transport.can_wait_for_notification()
        )

    def wait_for_notification(
        self,
        label: str,
        match: Callable[[bytes], bool],
        *,
        timeout: float,
        required: bool = True,
    ) -> bytes | None:
        if not self._connected or not self._client:
            if required:
                raise RuntimeError("Not connected to BLE device")
            return None
        return self._run(
            self._transport.wait_for_notification(
                label,
                match,
                timeout=timeout,
                required=required,
            )
        )

    def can_send_control_packet_wait_notification(self) -> bool:
        return bool(
            self._connected
            and self._client
            and self._transport.can_send_control_packet_wait_notification()
        )

    def send_control_packet_wait_notification(
        self,
        packet: bytes,
        *,
        label: str,
        match: Callable[[bytes], bool],
        timeout: float,
        required: bool = True,
    ) -> bytes | None:
        if not self.can_send_control_packet_wait_notification():
            if required:
                raise RuntimeError("BLE notification query unavailable")
            return None
        return self._run(
            self._transport.send_control_packet_wait_notification(
                packet,
                label=label,
                match=match,
                timeout=timeout,
                required=required,
            )
        )

    async def _send_async(self, data: bytes) -> None:
        """Delegate payload routing and chunking to the transport session."""
        await self._transport.send(
            self._client,
            data,
            mtu_size=self._mtu_size,
            timeout=self._timeout,
        )

    async def _pair_if_supported(self) -> None:
        """Run platform pairing when the bleak client exposes it."""
        pair = getattr(self._client, "pair", None)
        if not callable(pair):
            return
        try:
            result = await await_operation(pair(), operation="pair")
        except Exception as exc:
            raise RuntimeError(f"BLE pairing failed: {exc}") from exc
        if result is False:
            raise RuntimeError("BLE pairing failed")

    def close(self) -> None:
        """Attempt bounded teardown; retain failed cleanup for explicit retry."""
        self._closing = True
        self._connected = False
        close_error: BaseException | None = None
        try:
            self._disconnect_after_failed_connect()
        except BaseException as exc:
            close_error = exc
        try:
            self._cleanup_loop()
        except BaseException as exc:
            if close_error is None:
                raise
            _chain_cleanup_error(close_error, exc)
        if close_error is not None:
            raise close_error

    def _disconnect_after_failed_connect(self) -> None:
        """Disconnect without abandoning the client or its outstanding work."""
        self._closing = True
        self._connected = False
        if self._loop is None:
            if self._client is not None:
                raise RuntimeError("Cannot clean up BLE client without its event loop")
            return
        try:
            self._loop.run_until_complete(self._safe_disconnect_async())
        finally:
            if self._physical_disconnected and not any(
                not task.done() for task in self._lifecycle.tasks
            ):
                self._client = None
                self._transport = _BleakTransportSession(
                    transport_profile=self._ble_profile,
                    write_resolver=self._write_resolver,
                    reporter=self._reporter,
                )
                self._lifecycle = self._transport._lifecycle

    async def _safe_disconnect_async(self) -> None:
        """Defer caller cancellation until bounded physical cleanup is attempted."""
        self._closing = True
        self._connected = False
        deadline = asyncio.get_running_loop().time() + self._cleanup_timeout
        task = self._lifecycle.start("cleanup", lambda: self._cleanup_async(deadline))
        cancellation: asyncio.CancelledError | None = None
        while True:
            try:
                await self._lifecycle.wait(
                    task, deadline=deadline, cancel_on_cancel=False
                )
            except asyncio.CancelledError as exc:
                # A cancellation raised by cleanup itself is a cleanup outcome.
                if task.done():
                    if cancellation is not None:
                        raise cancellation from exc
                    raise
                cancellation = cancellation or exc
                continue
            except BaseException as exc:
                if cancellation is not None:
                    raise cancellation from exc
                raise
            if cancellation is not None:
                raise cancellation
            return

    async def _cleanup_async(self, deadline: float) -> None:
        loop = asyncio.get_running_loop()
        remaining = max(0.0, deadline - loop.time())
        stop_deadline = loop.time() + remaining / 2
        disconnect_deadline = loop.time() + remaining * 0.8
        self._lifecycle.cancel_pending()
        stop_error: BaseException | None = None
        disconnect_error: BaseException | None = None
        client = self._client
        may_reconnect = False

        async def disconnect() -> None:
            method = getattr(client, "disconnect", None)
            if not callable(method):
                raise RuntimeError("BLE client cannot disconnect")
            await await_operation(method(), operation="disconnect")
            self._physical_disconnected = True
            self._transport._started_notify_endpoints.clear()
            self._transport._clear_notification_state()

        if client is not None:
            self._transport._lifecycle = self._lifecycle
            self._transport._cleanup_deadline = stop_deadline
            try:
                await self._transport.stop_notify_if_started(client)
            except BaseException as exc:
                stop_error = exc
            finally:
                self._transport._cleanup_deadline = None

            may_reconnect = bool(self._lifecycle.pending())
            if not self._physical_disconnected:
                try:
                    await self._lifecycle.run(
                        "disconnect", disconnect, deadline=disconnect_deadline
                    )
                except BaseException as exc:
                    disconnect_error = exc
        else:
            self._physical_disconnected = True
        self._lifecycle.cancel_pending()
        quiescent = await self._lifecycle.quiesce(deadline=deadline - remaining * 0.05)
        if not quiescent:
            # A late setup operation could reconnect after this disconnect.
            # Once it settles, retry physical disconnect before releasing state.
            self._physical_disconnected = False
            if disconnect_error is None:
                disconnect_error = TimeoutError("BLE cleanup has unfinished operations")
        elif client is not None and may_reconnect:
            # The first disconnect may have finished before a cancelled setup
            # operation established its physical connection. Disconnect once
            # more after all previously owned work has settled.
            self._physical_disconnected = False
            try:
                await self._lifecycle.run(
                    "disconnect", disconnect, deadline=deadline - remaining * 0.02
                )
            except BaseException as exc:
                if disconnect_error is None:
                    disconnect_error = exc
                else:
                    _chain_cleanup_error(disconnect_error, exc)
        if disconnect_error is not None:
            self._physical_disconnected = False
        elif not self._physical_disconnected:
            disconnect_error = RuntimeError("BLE physical disconnect is incomplete")
        if stop_error is not None:
            if disconnect_error is not None:
                _chain_cleanup_error(stop_error, disconnect_error)
                raise stop_error
            if not isinstance(stop_error, Exception):
                raise stop_error
            # A printer that left by itself has nothing to unsubscribe from.
            self._reporter.debug(short="BLE", detail=f"While closing: {stop_error}")
        if disconnect_error is not None:
            raise disconnect_error

    def _cleanup_loop(self) -> None:
        """Release a private loop only after client and owned work are gone."""
        loop = self._loop
        if loop is None or self._client is not None:
            return
        if any(not task.done() for task in self._lifecycle.tasks):
            return
        _close_bleak_loop(loop)
        self._loop = None

    def _handle_notification(self, sender: Any, data: Any) -> None:
        source_uuid = getattr(sender, "uuid", sender)
        self._transport.handle_notification(
            bytes(data), source_uuid=str(source_uuid), source=sender
        )

    @classmethod
    def _find_notify_characteristic(cls, services):
        return _BleakTransportSession.find_notify_characteristic(services)


class _BleakBleAdapter(_BleBluetoothAdapter):
    """Bluetooth Low Energy adapter using bleak for GATT writes."""

    def __init__(self) -> None:
        self._device_cache: dict[str, Any] = {}

    def scan_blocking(self, timeout: float) -> list[DeviceInfo]:
        try:
            from bleak import BleakScanner
        except ImportError as exc:
            raise _missing_bleak_error() from exc

        async def scan() -> list[DeviceInfo]:
            # Production returns a mapping; legacy scanner fakes may return a list.
            devices: Any = await BleakScanner.discover(timeout=timeout, return_adv=True)
            results = []
            observed = (
                devices.values()
                if isinstance(devices, Mapping)
                else ((device, None) for device in devices)
            )
            for device, advertisement in observed:
                name = getattr(advertisement, "local_name", None) or device.name or ""
                self._device_cache[device.address.upper()] = device
                results.append(
                    DeviceInfo(
                        name=name,
                        address=device.address,
                        paired=None,
                        transport=DeviceTransport.BLE,
                        manufacturer_data=getattr(
                            advertisement, "manufacturer_data", None
                        ),
                    )
                )
            return results

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                devices = loop.run_until_complete(scan())
            finally:
                _close_bleak_loop(loop)
        except Exception as exc:
            raise RuntimeError(f"BLE scan failed: {exc}") from exc

        return devices

    def create_socket(
        self,
        pairing_hint: bool | None = None,
        ble_profile: BleTransportProfile | None = None,
        reporter: reporting.Reporter = reporting.DUMMY_REPORTER,
    ) -> SocketLike:
        return _BleakSocket(
            pairing_hint=pairing_hint,
            ble_profile=ble_profile,
            reporter=reporter,
            device_cache=self._device_cache,
        )

    def ensure_paired(self, address: str, pairing_hint: bool | None = None) -> None:
        return None
