"""Blocking work that must not hold up the event loop."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from typing import Any, TypeVar

T = TypeVar("T")


async def drain(task: asyncio.Task[Any]) -> None:
    """Wait for a task through any number of cancellations of the caller."""
    while not task.done():
        with suppress(asyncio.CancelledError, Exception):
            await asyncio.shield(task)
    if not task.cancelled():
        task.exception()


async def run_in_thread(work: Callable[[], T]) -> T:
    """Run work in a thread and return its result.

    A thread cannot be stopped. A cancelled caller therefore waits for it, so that
    it never closes an image or file that the thread still uses.
    """
    task = asyncio.create_task(asyncio.to_thread(work))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await drain(task)
        raise
