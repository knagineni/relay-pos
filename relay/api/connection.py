"""Cancel bounded agent work when its upstream connection closes."""

import asyncio

from fastapi import HTTPException


async def until_disconnect(request, work):
    async def wait_for_disconnect():
        while not await request.is_disconnected():
            await asyncio.sleep(0.25)

    run = asyncio.create_task(work)
    disconnected = asyncio.create_task(wait_for_disconnect())
    try:
        done, _ = await asyncio.wait((run, disconnected), return_when=asyncio.FIRST_COMPLETED)
        if run in done:
            return run.result()
        raise HTTPException(499, "Copilot request was cancelled.")
    finally:
        run.cancel()
        disconnected.cancel()
        await asyncio.gather(run, disconnected, return_exceptions=True)
