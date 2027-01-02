from __future__ import annotations

import asyncio
import unittest

from catlabel.core.resource_limits import MAX_PRINT_JOBS, ResourceLimitError
from catlabel.printing.job_spool import ProtocolJobSpool
from catlabel.protocol.job import ProtocolJob
from catlabel.protocol.steps import (
    ProtocolReplyExpectation,
    ProtocolReplyMatcher,
    ProtocolStep,
    ProtocolWriteChannel,
)


def _job_signature(job: ProtocolJob) -> tuple[object, ...]:
    return (
        job.payload,
        job.wait_for_completion,
        tuple(
            (
                step.label,
                step.data,
                step.operation,
                step.expect,
                step.timeout_sec,
                step.include_in_payload,
                step.reply_matcher,
                step.repeat_interval_sec,
                step.repeat_timeout_sec,
                step.write_channel,
                step.reply_required,
            )
            for step in job.steps
        ),
    )


class ProtocolJobSpoolTests(unittest.TestCase):
    def test_round_trip_preserves_every_step_field_and_matcher_identity(self) -> None:
        complete_calls: list[bytes] = []

        def complete(reply: bytes) -> bool:
            complete_calls.append(reply)
            return reply.endswith(b"!")

        def matches(reply: bytes | None) -> bool:
            return reply == b"accepted"

        query_matcher = ProtocolReplyMatcher(complete=complete, matches=matches)
        wait_matcher = ProtocolReplyMatcher(
            complete=lambda reply: reply.startswith(b"done"),
            matches=None,
        )
        original = ProtocolJob(
            steps=(
                ProtocolStep.send(
                    "binary header",
                    b"header",
                    write_channel=ProtocolWriteChannel.CONTROL,
                ),
                ProtocolStep.query(
                    "status query",
                    b"status?",
                    expect=ProtocolReplyExpectation.OK_OR_AA,
                    timeout_sec=3.5,
                    include_in_payload=False,
                    reply_matcher=query_matcher,
                    repeat_interval_sec=0.25,
                    repeat_timeout_sec=6.75,
                    reply_required=False,
                ),
                ProtocolStep.wait(
                    "completion wait",
                    reply_matcher=wait_matcher,
                    timeout_sec=8.0,
                    reply_required=False,
                ),
            ),
            wait_for_completion=True,
        )

        with ProtocolJobSpool() as spool:
            spool.append(original)
            restored = next(iter(spool))

        self.assertEqual(restored.payload, original.payload)
        self.assertTrue(restored.wait_for_completion)
        self.assertEqual(len(restored.steps), len(original.steps))
        for actual, expected in zip(restored.steps, original.steps, strict=True):
            self.assertEqual(actual.label, expected.label)
            self.assertEqual(actual.data, expected.data)
            self.assertIs(actual.operation, expected.operation)
            self.assertIs(actual.expect, expected.expect)
            self.assertEqual(actual.timeout_sec, expected.timeout_sec)
            self.assertEqual(actual.include_in_payload, expected.include_in_payload)
            self.assertEqual(actual.repeat_interval_sec, expected.repeat_interval_sec)
            self.assertEqual(actual.repeat_timeout_sec, expected.repeat_timeout_sec)
            self.assertIs(actual.write_channel, expected.write_channel)
            self.assertEqual(actual.reply_required, expected.reply_required)
            self.assertIs(actual.reply_matcher, expected.reply_matcher)

        restored_query = restored.steps[1].reply_matcher
        self.assertIsNotNone(restored_query)
        assert restored_query is not None
        self.assertIs(restored_query.complete, complete)
        self.assertIs(restored_query.matches, matches)
        assert restored_query.matches is not None
        self.assertTrue(restored_query.complete(b"reply!"))
        self.assertTrue(restored_query.matches(b"accepted"))
        self.assertEqual(complete_calls, [b"reply!"])
        self.assertIs(restored.steps[2].reply_matcher, wait_matcher)

    def test_no_step_payload_is_preserved_and_iteration_repeats_in_order(self) -> None:
        jobs = (
            ProtocolJob(payload=b"opaque\x00first", wait_for_completion=True),
            ProtocolJob(payload=b"second", wait_for_completion=False),
            ProtocolJob(payload=b"third", wait_for_completion=True),
        )
        with ProtocolJobSpool() as spool:
            for job in jobs:
                spool.append(job)

            self.assertEqual(len(spool), len(jobs))
            first_pass = [_job_signature(job) for job in spool]
            second_pass = [_job_signature(job) for job in spool]

        expected = [_job_signature(job) for job in jobs]
        self.assertEqual(first_pass, expected)
        self.assertEqual(second_pass, expected)

    def test_the_byte_limit_counts_every_job(self) -> None:
        with ProtocolJobSpool(max_bytes=10) as spool:
            spool.append(ProtocolJob(payload=b"first"))
            with self.assertRaises(ResourceLimitError):
                spool.append(ProtocolJob(payload=b"second"))
            spool.append(ProtocolJob(payload=b"third"))
            self.assertEqual([job.payload for job in spool], [b"first", b"third"])

    def test_job_count_limit_preserves_existing_jobs(self) -> None:
        with ProtocolJobSpool() as spool:
            for index in range(MAX_PRINT_JOBS):
                spool.append(ProtocolJob(payload=str(index).encode("ascii")))

            with self.assertRaises(ResourceLimitError):
                spool.append(ProtocolJob(payload=b"overflow"))

            self.assertEqual(len(list(spool)), MAX_PRINT_JOBS)
            self.assertEqual(len(spool), MAX_PRINT_JOBS)
            self.assertEqual(next(iter(spool)).payload, b"0")

    def test_the_file_is_closed_even_when_the_print_is_cancelled(self) -> None:
        spool = ProtocolJobSpool()
        with self.assertRaises(asyncio.CancelledError), spool:
            spool.append(ProtocolJob(payload=b"encoded"))
            raise asyncio.CancelledError

        self.assertTrue(spool._file.closed)


if __name__ == "__main__":
    unittest.main()
