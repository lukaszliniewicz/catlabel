"""Family-agnostic BLE transport helpers for the bleak adapter."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, replace
from typing import Any

from .... import reporting
from ....core.async_operations import await_operation
from ....devices import BleTransportProfile
from ..bleak_lifecycle import _BleakLifecycle, _chain_cleanup_error
from .bleak_adapter_endpoint_resolver import (
    _BleWriteEndpointResolver,
    _characteristic_identity,
    _WriteSelection,
)


@dataclass
class _BleakBindings:
    write_char: Any = None
    bulk_write_char: Any = None
    notify_char: Any = None
    control_notify_char: Any = None
    write_selection_strategy: str = "unknown"
    write_response_preference: bool | None = None
    write_service_uuid: str = ""
    write_char_uuid: str = ""
    bulk_write_char_uuid: str = ""
    notify_char_uuid: str = ""
    control_notify_char_uuid: str = ""


@dataclass
class _NotificationWaiter:
    label: str
    match: Callable[[bytes], bool]
    future: asyncio.Future[bytes]


class _BleakTransportSession:
    """Encapsulates endpoint binding and delegates family runtime to controllers."""

    def __init__(
        self,
        transport_profile: BleTransportProfile,
        write_resolver: _BleWriteEndpointResolver,
        reporter: reporting.Reporter,
    ) -> None:
        self._transport_profile = transport_profile
        self._write_resolver = write_resolver
        self._reporter = reporter
        self.bindings = _BleakBindings()
        self.notify_started = False
        self._started_notify_endpoints: list[Any] = []
        self._write_selection: _WriteSelection | None = None
        self.flow_can_write = True
        self._client: Any = None
        self._mtu_size = 180
        self._verified_payload: int | None = None
        # Stateful protocol behavior is selected by the printing layer and
        # attached explicitly. Transport never selects a controller by family.
        self._runtime_controller: Any = None
        self._runtime_initialized = False
        self._runtime_stopped = False
        self._lifecycle = _BleakLifecycle()
        self._cleanup_deadline: float | None = None
        self._notification_history: list[bytes] = []
        self._notification_waiters: list[_NotificationWaiter] = []

    def apply_write_selection(self, selection: _WriteSelection) -> None:
        self._write_selection = selection
        self.bindings.write_char = selection.char
        self.bindings.write_selection_strategy = selection.strategy
        self.bindings.write_response_preference = selection.response_preference
        self.bindings.write_service_uuid = selection.service_uuid
        self.bindings.write_char_uuid = selection.char_uuid
        self.report_debug(
            "selected write characteristic "
            f"service={self.bindings.write_service_uuid} char={self.bindings.write_char_uuid} "
            f"strategy={self.bindings.write_selection_strategy} "
            f"response_preference={self.bindings.write_response_preference}"
        )

    @property
    def _started_notify_uuids(self) -> list[str]:
        """Diagnostic UUIDs; cleanup ownership is held by endpoint objects."""
        return [
            _BleWriteEndpointResolver._normalize_uuid(getattr(endpoint, "uuid", ""))
            for endpoint in self._started_notify_endpoints
        ]

    def configure_endpoints(self, services: Iterable[object]) -> None:
        services = tuple(services)
        selection = self._write_selection
        if selection is None or not any(
            selection.service is service for service in services
        ):
            selection = self._write_resolver.resolve(
                services, profile=self._transport_profile
            )
        else:
            profile = self._transport_profile
            for expected, actual in (
                (profile.preferred_service_uuid, selection.service_uuid),
                (profile.preferred_write_char_uuid, selection.char_uuid),
            ):
                if (
                    expected
                    and self._write_resolver._normalize_uuid(expected) != actual
                ):
                    raise RuntimeError(
                        "Selected BLE write endpoint does not match its profile"
                    )
            notify, bulk, control = self._write_resolver._resolve_layout(
                selection.service, services, profile
            )
            selection = replace(
                selection,
                notify_char=notify,
                bulk_write_char=bulk,
                control_notify_char=control,
            )
        if selection is None:
            raise RuntimeError("Could not resolve a complete writable BLE GATT layout")
        self.apply_write_selection(selection)
        for name, endpoint in (
            ("bulk_write", selection.bulk_write_char),
            ("notify", selection.notify_char),
            ("control_notify", selection.control_notify_char),
        ):
            setattr(self.bindings, f"{name}_char", endpoint)
            uuid = _BleWriteEndpointResolver._normalize_uuid(
                getattr(endpoint, "uuid", "")
            )
            setattr(self.bindings, f"{name}_char_uuid", uuid)
            if endpoint is not None:
                self.report_debug(f"selected {name} characteristic char={uuid}")

    async def start_notify_if_available(self, client: Any, callback) -> None:
        endpoints: dict[tuple[str, int], Any] = {}
        for endpoint in (self.bindings.notify_char, self.bindings.control_notify_char):
            if endpoint is not None:
                endpoints.setdefault(_characteristic_identity(endpoint), endpoint)
        if not endpoints:
            return
        start_notify = getattr(client, "start_notify", None)
        if not callable(start_notify):
            if self.bindings.control_notify_char_uuid:
                raise RuntimeError(
                    "BLE client cannot subscribe to the configured control "
                    "notification characteristic"
                )
            return
        try:
            for endpoint in endpoints.values():
                uuid = _BleWriteEndpointResolver._normalize_uuid(
                    getattr(endpoint, "uuid", "")
                )

                def channel_callback(_sender, data, *, source=endpoint):
                    callback(source, data)

                await await_operation(
                    start_notify(endpoint, channel_callback),
                    operation="start_notify",
                )
                self._started_notify_endpoints.append(endpoint)
                self.notify_started = bool(
                    self.bindings.notify_char is not None
                    and any(
                        _characteristic_identity(started)
                        == _characteristic_identity(self.bindings.notify_char)
                        for started in self._started_notify_endpoints
                    )
                )
                self.report_debug(f"subscribed to notify characteristic {uuid}")
        except BaseException:
            try:
                await self._unsubscribe_started(client)
            except BaseException as cleanup_error:
                with suppress(BaseException):
                    self.report_debug(
                        f"notify subscription rollback failed: {cleanup_error}"
                    )
            finally:
                self._clear_notification_state()
            raise

    async def attach_runtime_controller(
        self,
        runtime_controller: Any,
        *,
        mtu_size: int,
        timeout: float,
    ) -> None:
        if runtime_controller is None:
            return
        if runtime_controller is not self._runtime_controller:
            runtime_controller.adopt_previous(self._runtime_controller)
            self._runtime_controller = runtime_controller
            self._runtime_initialized = False
            self._runtime_stopped = False
        if not self._runtime_initialized:
            await self._runtime_controller.initialize_connection(
                self,
                mtu_size=mtu_size,
                timeout=timeout,
            )
            await self._runtime_controller.after_initialize(self, timeout=timeout)
            self._runtime_initialized = True

    async def stop_notify_if_started(self, client: Any) -> None:
        stop_error: BaseException | None = None
        unsubscribe_error: BaseException | None = None
        if self._runtime_controller is not None and not self._runtime_stopped:
            try:

                async def stop_runtime() -> None:
                    await self._runtime_controller.stop(self)
                    self._runtime_stopped = True

                deadline = self._cleanup_deadline
                if deadline is None:
                    deadline = asyncio.get_running_loop().time() + 5.0
                # Leave time for every outstanding unsubscribe, even if the
                # runtime ignores its cancellation request.
                budget = max(0.0, deadline - asyncio.get_running_loop().time())
                await self._lifecycle.run(
                    "runtime-stop",
                    stop_runtime,
                    deadline=asyncio.get_running_loop().time()
                    + budget / (len(self._started_notify_endpoints) + 1),
                )
            except BaseException as exc:
                stop_error = exc
        try:
            await self._unsubscribe_started(client)
        except BaseException as exc:
            unsubscribe_error = exc
        finally:
            self._clear_notification_state()
        if stop_error is not None:
            if unsubscribe_error is not None:
                _chain_cleanup_error(stop_error, unsubscribe_error)
            raise stop_error
        if unsubscribe_error is not None:
            raise unsubscribe_error

    async def _unsubscribe_started(self, client: Any) -> None:
        error: BaseException | None = None
        stop_notify = getattr(client, "stop_notify", None)
        if not callable(stop_notify):
            if self._started_notify_endpoints:
                raise RuntimeError("BLE client cannot unsubscribe notifications")
            return
        deadline = self._cleanup_deadline
        if deadline is None:
            deadline = asyncio.get_running_loop().time() + 5.0
        endpoints = tuple(self._started_notify_endpoints)
        for index, endpoint in enumerate(endpoints):
            key = _characteristic_identity(endpoint)
            uuid = _BleWriteEndpointResolver._normalize_uuid(
                getattr(endpoint, "uuid", "")
            )

            async def unsubscribe(endpoint: Any = endpoint, key=key) -> None:
                await await_operation(stop_notify(endpoint), operation="stop_notify")
                self._started_notify_endpoints[:] = [
                    started
                    for started in self._started_notify_endpoints
                    if _characteristic_identity(started) != key
                ]

            remaining = max(0.0, deadline - asyncio.get_running_loop().time())
            try:
                await self._lifecycle.run(
                    f"unsubscribe:{key}",
                    unsubscribe,
                    deadline=asyncio.get_running_loop().time()
                    + remaining / (len(endpoints) - index),
                )
            except BaseException as exc:
                if error is None:
                    error = exc
                with suppress(BaseException):
                    self.report_debug(
                        f"failed to unsubscribe notify characteristic {uuid}: {exc}"
                    )
        if error is not None:
            raise error

    def _clear_notification_state(self) -> None:
        self.notify_started = False
        for waiter in self._notification_waiters:
            if not waiter.future.done():
                waiter.future.cancel()
        self._notification_waiters.clear()
        self._notification_history.clear()

    async def initialize_connection(
        self,
        client: Any,
        *,
        mtu_size: int,
        timeout: float,
        verified_payload: int | None = None,
    ) -> None:
        self._client = client
        self._mtu_size = mtu_size
        self._verified_payload = verified_payload
        _ = timeout

    async def send(
        self,
        client: Any,
        data: bytes,
        *,
        mtu_size: int,
        timeout: float,
    ) -> None:
        self._client = client
        self._mtu_size = mtu_size
        if not self.bindings.write_char:
            raise RuntimeError("No write characteristic available")
        await self._send_standard(client, data, mtu_size=mtu_size, timeout=timeout)

    async def _send_standard(
        self,
        client: Any,
        data: bytes,
        *,
        mtu_size: int,
        timeout: float,
    ) -> None:
        if self._runtime_controller is not None:
            self._runtime_controller.on_standard_send_started(self)
            data = self._runtime_controller.prepare_standard_payload(self, data)
            self._runtime_controller.track_outgoing_query_status(self, data)
        try:
            response = self._resolve_response_mode(
                self.bindings.write_char,
                self.bindings.write_selection_strategy,
                self.bindings.write_response_preference,
            )
            self.report_debug(
                f"write mode response={response} strategy={self.bindings.write_selection_strategy} "
                f"char={self.bindings.write_char_uuid}"
            )
            mtu_payload = self._effective_mtu_payload(
                self.bindings.write_char,
                mtu_size,
                response=response,
                reserve=self._transport_profile.write_without_response_payload_reserve,
                verified_payload=self._verified_payload,
            )
            await self._write_chunks(
                client,
                self.bindings.write_char,
                data,
                response=response,
                chunk_size=min(mtu_payload, self._transport_profile.standard_chunk_cap),
                delay_seconds=self._transport_profile.standard_write_delay_ms / 1000.0,
                timeout=timeout,
                wait_for_flow=self._transport_profile.flow_controlled_standard_write,
            )
        finally:
            if self._runtime_controller is not None:
                self._runtime_controller.on_standard_send_finished(self)

    async def _write_chunks(
        self,
        client: Any,
        char: Any,
        data: bytes,
        *,
        response: bool,
        chunk_size: int,
        delay_seconds: float,
        timeout: float,
        wait_for_flow: bool = False,
    ) -> None:
        for offset in range(0, len(data), chunk_size):
            if wait_for_flow:
                await self._wait_for_flow(timeout)
            chunk = data[offset : offset + chunk_size]
            before_write = (
                getattr(self._runtime_controller, "before_write", None)
                if self._runtime_controller is not None
                else None
            )
            if callable(before_write):
                await await_operation(
                    before_write(self, size=len(chunk), timeout=timeout),
                    operation="before_write",
                )
            await client.write_gatt_char(char, chunk, response=response)
            if delay_seconds:
                await asyncio.sleep(delay_seconds)

    async def _wait_for_flow(self, timeout: float) -> None:
        flow_timeout = self._transport_profile.flow_resume_timeout_s
        deadline = asyncio.get_running_loop().time() + (
            timeout if flow_timeout is None else flow_timeout
        )
        while not self.flow_can_write:
            if asyncio.get_running_loop().time() > deadline:
                raise TimeoutError("Timed out waiting for BLE flow-control resume")
            await asyncio.sleep(0.01)

    def handle_notification(
        self, payload: bytes, *, source_uuid: str = "", source: Any = None
    ) -> None:
        if source is not None:
            identity = _characteristic_identity(source)
            selected = (self.bindings.notify_char, self.bindings.control_notify_char)
            if not any(
                endpoint is not None and _characteristic_identity(endpoint) == identity
                for endpoint in selected
            ):
                return
            control = self.bindings.control_notify_char
            is_control = bool(
                control is not None and _characteristic_identity(control) == identity
            )
        else:
            is_control = bool(
                self.bindings.control_notify_char_uuid
                and _BleWriteEndpointResolver._normalize_uuid(source_uuid)
                == self.bindings.control_notify_char_uuid
            )
        source_uuid = _BleWriteEndpointResolver._normalize_uuid(source_uuid)
        if is_control:
            controller = self._runtime_controller
            handle_control = getattr(controller, "handle_control_notification", None)
            try:
                if callable(handle_control):
                    handle_control(self, payload)
            finally:
                self.report_debug(f"BLE notify source={source_uuid}: {payload.hex()}")
            return

        self._notification_history.append(bytes(payload))
        if len(self._notification_history) > 64:
            del self._notification_history[:-64]
        if self._runtime_controller is not None:
            self._runtime_controller.handle_notification(self, payload)
        for waiter in tuple(self._notification_waiters):
            if waiter.future.done() or not waiter.match(payload):
                continue
            with suppress(ValueError):
                self._notification_history.remove(payload)
            waiter.future.set_result(bytes(payload))
            self._notification_waiters.remove(waiter)
        self.report_debug(f"BLE notify source={source_uuid}: {payload.hex()}")

    def set_flow_paused(self, paused: bool, *, payload: bytes = b"") -> None:
        self.flow_can_write = not paused
        state = "pause" if paused else "resume"
        self.report_debug(f"flow {state}: {payload.hex()}")

    async def hold(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    def can_wait_for_notification(self) -> bool:
        return self.notify_started

    def can_send_control_packet_wait_notification(self) -> bool:
        return self.can_send_control_packet() and self.can_wait_for_notification()

    async def wait_for_notification(
        self,
        label: str,
        match: Callable[[bytes], bool],
        *,
        timeout: float,
        required: bool = True,
    ) -> bytes | None:
        for index in range(len(self._notification_history) - 1, -1, -1):
            payload = self._notification_history[index]
            if match(payload):
                del self._notification_history[index]
                return payload
        if not self.can_wait_for_notification():
            if required:
                raise RuntimeError(f"BLE notification wait unavailable for {label}")
            return None
        future: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        waiter = _NotificationWaiter(label=label, match=match, future=future)
        self._notification_waiters.append(waiter)
        try:
            return await asyncio.wait_for(
                asyncio.shield(future), timeout=max(0.0, timeout)
            )
        except TimeoutError as exc:
            if required:
                raise TimeoutError(
                    f"Timed out waiting for BLE notification: {label}"
                ) from exc
            return None
        finally:
            if waiter in self._notification_waiters:
                self._notification_waiters.remove(waiter)

    async def send_control_packet_wait_notification(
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
                raise RuntimeError(f"BLE notification query unavailable for {label}")
            return None
        future: asyncio.Future[bytes] = asyncio.get_running_loop().create_future()
        waiter = _NotificationWaiter(label=label, match=match, future=future)
        self._notification_waiters.append(waiter)
        try:
            sent = await self.send_control_packet(packet, timeout=timeout)
            if not sent:
                if required:
                    raise RuntimeError(
                        f"BLE control send failed before waiting for {label}"
                    )
                return None
            try:
                return await asyncio.wait_for(
                    asyncio.shield(future),
                    timeout=max(0.0, timeout),
                )
            except TimeoutError as exc:
                if required:
                    raise TimeoutError(
                        f"Timed out waiting for BLE notification: {label}"
                    ) from exc
                return None
        finally:
            if waiter in self._notification_waiters:
                self._notification_waiters.remove(waiter)

    @staticmethod
    def _find_characteristic_by_uuid(
        services: Iterable[object],
        char_uuid: str,
        *,
        preferred_service_uuid: str = "",
    ) -> Any | None:
        target = _BleWriteEndpointResolver._normalize_uuid(char_uuid)
        preferred_service = _BleWriteEndpointResolver._normalize_uuid(
            preferred_service_uuid
        )
        if preferred_service:
            for service in services:
                service_uuid = _BleWriteEndpointResolver._normalize_uuid(
                    getattr(service, "uuid", "")
                )
                if service_uuid != preferred_service:
                    continue
                for characteristic in getattr(service, "characteristics", []):
                    if (
                        _BleWriteEndpointResolver._normalize_uuid(
                            getattr(characteristic, "uuid", "")
                        )
                        == target
                    ):
                        return characteristic
        for service in services:
            for characteristic in getattr(service, "characteristics", []):
                if (
                    _BleWriteEndpointResolver._normalize_uuid(
                        getattr(characteristic, "uuid", "")
                    )
                    == target
                ):
                    return characteristic
        return None

    @classmethod
    def find_notify_characteristic(cls, services: Iterable[object]) -> Any | None:
        return _BleWriteEndpointResolver.find_notify_characteristic(services)

    def _resolve_response_mode(
        self,
        characteristic: Any,
        strategy: str,
        response_preference: bool | None,
    ) -> bool:
        return self._write_resolver.resolve_response_mode(
            getattr(characteristic, "properties", []),
            strategy,
            response_preference,
        )

    @staticmethod
    def _effective_mtu_payload(
        characteristic: Any,
        fallback: int,
        *,
        response: bool,
        reserve: int = 0,
        fallback_reserve: int = 0,
        verified_payload: int | None = None,
    ) -> int:
        if response:
            return fallback
        payload = (
            fallback - fallback_reserve
            if verified_payload is None
            else min(verified_payload, 512)
        )
        try:
            max_without_response = getattr(
                characteristic,
                "max_write_without_response_size",
                None,
            )
        except Exception:
            max_without_response = None
        if (
            isinstance(max_without_response, int)
            and max_without_response > 0
            and (verified_payload is None or max_without_response != 20)
        ):
            payload = (
                min(max_without_response, 512)
                if verified_payload is None
                else min(payload, max_without_response, 512)
            )
        if reserve > 0:
            payload -= reserve
        return max(1, payload)

    def report_debug(self, message: str) -> None:
        self._reporter.debug(short="BLE", detail=message)

    def report_warning(self, *, short: str, detail: str) -> None:
        self._reporter.warning(short=short, detail=detail)

    def can_send_control_packet(self) -> bool:
        return bool(self._client and self.bindings.write_char)

    def can_send_standard_payload(self) -> bool:
        return self.can_send_control_packet()

    def can_send_bulk_payload(self) -> bool:
        return bool(
            self._client
            and self.bindings.bulk_write_char
            and self._transport_profile.bulk_write is not None
        )

    def can_query_control_packet(self) -> bool:
        # GATT request/reply is represented by an atomic write+notification
        # operation, not by a socket-style read.
        return False

    async def send_control_packet(self, packet: bytes, *, timeout: float = 1.0) -> bool:
        if not self.can_send_control_packet():
            return False
        response = self._resolve_response_mode(
            self.bindings.write_char,
            self.bindings.write_selection_strategy,
            self.bindings.write_response_preference,
        )
        await self._write_chunks(
            self._client,
            self.bindings.write_char,
            packet,
            response=response,
            chunk_size=min(
                self._effective_mtu_payload(
                    self.bindings.write_char,
                    self._mtu_size,
                    response=response,
                    reserve=self._transport_profile.write_without_response_payload_reserve,
                    verified_payload=self._verified_payload,
                ),
                self._transport_profile.standard_chunk_cap,
            ),
            delay_seconds=self._transport_profile.standard_write_delay_ms / 1000.0,
            timeout=timeout,
        )
        return True

    async def query_control_packet(
        self,
        packet: bytes,
        *,
        timeout: float = 1.0,
        reply_complete=None,
    ) -> bytes | None:
        _ = packet, timeout, reply_complete
        return None

    async def send_standard_payload(self, data: bytes, *, timeout: float = 1.0) -> bool:
        if not self.can_send_standard_payload():
            return False
        response = self._resolve_response_mode(
            self.bindings.write_char,
            self.bindings.write_selection_strategy,
            self.bindings.write_response_preference,
        )
        await self._write_chunks(
            self._client,
            self.bindings.write_char,
            data,
            response=response,
            chunk_size=min(
                self._effective_mtu_payload(
                    self.bindings.write_char,
                    self._mtu_size,
                    response=response,
                    reserve=self._transport_profile.write_without_response_payload_reserve,
                    verified_payload=self._verified_payload,
                ),
                self._transport_profile.standard_chunk_cap,
            ),
            delay_seconds=self._transport_profile.standard_write_delay_ms / 1000.0,
            timeout=timeout,
            wait_for_flow=self._transport_profile.flow_controlled_standard_write,
        )
        return True

    async def send_bulk_payload(self, data: bytes, *, timeout: float = 1.0) -> bool:
        bulk_write = self._transport_profile.bulk_write
        if not self.can_send_bulk_payload() or bulk_write is None:
            return False
        response = self._resolve_response_mode(
            self.bindings.bulk_write_char,
            "preferred_uuid",
            False,
        )
        await self._write_chunks(
            self._client,
            self.bindings.bulk_write_char,
            data,
            response=response,
            chunk_size=min(
                self._effective_mtu_payload(
                    self.bindings.bulk_write_char,
                    self._mtu_size,
                    response=response,
                    reserve=self._transport_profile.write_without_response_payload_reserve,
                    fallback_reserve=bulk_write.fallback_payload_reserve,
                    verified_payload=self._verified_payload,
                ),
                bulk_write.chunk_cap,
            ),
            delay_seconds=bulk_write.write_delay_ms / 1000.0,
            timeout=timeout,
            wait_for_flow=bulk_write.flow_controlled,
        )
        return True
