"""Stop work whose client has gone away."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from contextlib import suppress
from typing import Any, TypeVar

from fastapi import HTTPException, Request

_T = TypeVar("_T")
_POLL_SECONDS = 0.5


async def run_until_disconnect(
    request: Request, operation: Coroutine[Any, Any, _T]
) -> _T:
    """Cancel the operation, and wait for it to stop, if the client disconnects."""
    task = asyncio.create_task(operation)
    try:
        while not (await asyncio.wait((task,), timeout=_POLL_SECONDS))[0]:
            if await request.is_disconnected():
                raise HTTPException(status_code=499, detail="Client disconnected.")
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
