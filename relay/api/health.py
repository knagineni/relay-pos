"""Expose process liveness and dependency readiness for service probes."""

from inspect import iscoroutinefunction

from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

LIVE = "/health/live"
READY = "/health/ready"


def attach(app, *checks, legacy=False):
    async def live():
        return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})

    async def ready():
        try:
            for check in checks:
                if iscoroutinefunction(check):
                    await check()
                else:
                    await run_in_threadpool(check)
        except Exception:
            return JSONResponse(
                {"status": "unavailable"}, status_code=503, headers={"Cache-Control": "no-store"},
            )
        return await live()

    app.add_api_route(LIVE, live, include_in_schema=False)
    app.add_api_route(READY, ready, include_in_schema=False)
    if legacy:
        app.add_api_route("/health", live, include_in_schema=False)
