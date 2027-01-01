from __future__ import annotations

from contextlib import AsyncExitStack
from typing import Any

from .. import reporting
from ..protocol import (
    ProtocolJob,
    ProtocolStep,
    ProtocolStepOperation,
    ProtocolWriteChannel,
)
from .errors import PrinterNotReadyError
from .runtime.base import PreparedRuntimeContext, RuntimeController
from .runtime.factory import runtime_controller_for_device
from .runtime.session import RuntimeConnectionSession
from .runtime.v5x import V5XRuntimeController
from .step_execution import bytes_preview, execute_protocol_step, reply_matches_for

_DEFAULT_RUNTIME_CONTEXT = PreparedRuntimeContext()


async def send_prepared_job(
    device,
    connection,
    job: ProtocolJob,
    *,
    timeout: float = 1.0,
    reporter: reporting.Reporter = reporting.DUMMY_REPORTER,
    runtime_context: PreparedRuntimeContext = _DEFAULT_RUNTIME_CONTEXT,
) -> None:
    """Send one job without discarding its ordered protocol operations."""

    session = RuntimeConnectionSession(connection, reporter=reporter)
    if (
        any(step.write_channel is ProtocolWriteChannel.CONTROL for step in job.steps)
        and not session.can_send_control_packet()
    ):
        raise RuntimeError("This printer job requires a control write route")
    if (
        any(step.write_channel is ProtocolWriteChannel.BULK for step in job.steps)
        and not session.can_send_bulk_payload()
    ):
        raise RuntimeError("This printer job requires a bulk write route")
    controller = runtime_context.runtime_controller
    if controller is None:
        # Skipping final physical completion must not skip protocol ACKs or flow control.
        controller = runtime_controller_for_device(device)
    if controller is not None:
        await session.attach_runtime_controller(controller, timeout=timeout)

    try:
        async with AsyncExitStack() as scope:
            if controller is not None:
                try:
                    await scope.enter_async_context(
                        controller.job_scope(session, job, timeout=timeout)
                    )
                except PrinterNotReadyError as exc:
                    exc.delivery_uncertain = False  # Nothing of this job was sent.
                    raise
            await _send_job(session, connection, job, controller, timeout=timeout)
    except Exception as exc:
        # A fault stops the next write, so the transport reports a failed write.
        fault = PrinterNotReadyError.behind(exc)
        if fault is None or fault is exc:
            raise
        raise fault from None


async def _send_job(
    session: RuntimeConnectionSession,
    connection: Any,
    job: ProtocolJob,
    controller: RuntimeController | None,
    *,
    timeout: float,
) -> None:
    sent = False
    if job.steps:
        if controller is not None:
            sent = await controller.send_protocol_steps(
                session, job.steps, timeout=timeout
            )
            if not sent and isinstance(controller, V5XRuntimeController):
                raise RuntimeError(
                    "V5X step plans must be handled by their acknowledgement runtime"
                )
        if not sent:
            await _send_protocol_steps(session, job.steps, timeout=timeout)
            sent = True
    elif controller is not None:
        # Compatibility for the currently ported V5 runtimes, whose builders
        # still expose a stream while their runtime performs split transfers.
        sent = await controller.send_payload(session, job.payload, timeout=timeout)

    if not sent:
        await connection.send(job)

    if controller is not None and job.wait_for_completion:
        await controller.wait_for_completion(session, timeout=timeout)


async def _send_protocol_steps(
    session: RuntimeConnectionSession,
    steps: tuple[ProtocolStep, ...],
    *,
    timeout: float,
) -> None:
    if any(step.operation is ProtocolStepOperation.QUERY for step in steps) and not (
        session.can_query_control_packet()
        or session.can_send_control_packet_wait_notification()
    ):
        raise RuntimeError("This printer job requires request/reply protocol support")
    if (
        any(step.operation is ProtocolStepOperation.WAIT for step in steps)
        and not session.can_wait_for_notification()
    ):
        raise RuntimeError("This printer job requires BLE notification support")

    for step in steps:
        reply = await execute_protocol_step(session, step, timeout=timeout)
        if step.operation is ProtocolStepOperation.SEND:
            continue
        if step.reply_required and not reply_matches_for(step, reply):
            raise RuntimeError(
                f"Protocol step {step.label!r} received an unexpected reply: "
                f"{bytes_preview(reply)}"
            )
