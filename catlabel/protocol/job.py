from __future__ import annotations

from .steps import ProtocolStep


class ProtocolJob:
    """Stateless payload and execution policy, independent of a live session."""

    def __init__(
        self,
        payload: bytes | None = None,
        *,
        steps: tuple[ProtocolStep, ...] = (),
        wait_for_completion: bool = False,
    ) -> None:
        normalized_steps = tuple(steps)
        steps_payload = b"".join(
            step.data for step in normalized_steps if step.include_in_payload
        )
        if payload is None:
            normalized_payload = steps_payload
        else:
            normalized_payload = bytes(payload)
            if normalized_steps and normalized_payload != steps_payload:
                raise ValueError(
                    "Protocol job payload does not match included protocol steps"
                )
        self.payload = normalized_payload
        self.steps = normalized_steps
        self.wait_for_completion = bool(wait_for_completion)
