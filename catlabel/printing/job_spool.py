from __future__ import annotations

import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, replace

from ..core.resource_limits import MAX_PRINT_JOBS, MAX_REQUEST_BYTES, ResourceLimitError
from ..protocol.job import ProtocolJob
from ..protocol.steps import ProtocolStep


@dataclass(frozen=True)
class _SpooledJob:
    sizes: tuple[int, ...]  # Of the payload, or of each step if there are steps.
    steps: tuple[ProtocolStep, ...]  # Without their data.
    wait_for_completion: bool


class ProtocolJobSpool:
    """Keep the encoded labels of a batch in a temporary file until they are sent.

    All labels are encoded before the first is sent, so that one that cannot be
    printed stops the batch before it uses any paper.
    """

    def __init__(self, *, max_bytes: int = MAX_REQUEST_BYTES * 4) -> None:
        self._max_bytes = max_bytes
        self._bytes = 0
        self._jobs: list[_SpooledJob] = []
        self._file = tempfile.TemporaryFile()  # noqa: SIM115

    def __enter__(self) -> ProtocolJobSpool:
        return self

    def __exit__(self, *_exception: object) -> None:
        self.close()

    def append(self, job: ProtocolJob) -> None:
        if len(self._jobs) >= MAX_PRINT_JOBS:
            raise ResourceLimitError(
                f"Protocol job spool exceeds the {MAX_PRINT_JOBS}-job limit."
            )
        data = [step.data for step in job.steps] or [job.payload]
        sizes = tuple(map(len, data))
        if self._bytes + sum(sizes) > self._max_bytes:
            raise ResourceLimitError(
                f"Protocol job spool exceeds its {self._max_bytes}-byte limit."
            )
        self._file.writelines(data)
        self._bytes += sum(sizes)
        steps = tuple(replace(step, data=b"") for step in job.steps)
        self._jobs.append(_SpooledJob(sizes, steps, job.wait_for_completion))

    def __iter__(self) -> Iterator[ProtocolJob]:
        offset = 0
        for job in self._jobs:
            self._file.seek(offset)
            data = [self._file.read(size) for size in job.sizes]
            offset += sum(job.sizes)
            yield ProtocolJob(
                payload=None if job.steps else data[0],
                steps=tuple(
                    replace(step, data=part)
                    for step, part in zip(job.steps, data, strict=False)
                ),
                wait_for_completion=job.wait_for_completion,
            )

    def __len__(self) -> int:
        return len(self._jobs)

    def close(self) -> None:
        self._file.close()
