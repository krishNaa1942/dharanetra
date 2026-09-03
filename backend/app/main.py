import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api import (
    events,
    facilities,
    forecast,
    health,
    impact,
    ingest,
    models,
    operations,
    sensors,
    simulator,
    twin,
    water_quality,
    weather,
)
from app.config import settings
from app.database import run_migrations
from app.services.metrics import registry
from app.services.model_retrain import auto_retrain_loop
from app.services.mqtt_subscriber import mqtt_watchdog
from app.services.retention import retention_loop

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dharanetra")

_TASK_RESTART_DELAY = 30  # seconds before re-spawning a crashed background task


async def _supervised(coro_fn, name: str) -> None:
    """Run `coro_fn()` in a self-healing loop.

    If the coroutine raises any exception (other than CancelledError) it is
    logged and the task is restarted after `_TASK_RESTART_DELAY` seconds.
    This prevents a single transient error from permanently killing a
    background worker.
    """
    while True:
        try:
            await coro_fn()
        except asyncio.CancelledError:
            logger.info("Background task '%s' cancelled — shutting down", name)
            raise
        except Exception:
            logger.exception(
                "Background task '%s' crashed — restarting in %ss",
                name,
                _TASK_RESTART_DELAY,
            )
            await asyncio.sleep(_TASK_RESTART_DELAY)


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    background_tasks: list[asyncio.Task] = []

    if settings.mqtt_enabled:
        background_tasks.append(
            asyncio.create_task(_supervised(mqtt_watchdog, "mqtt_watchdog"))
        )
        logger.info("MQTT subscriber enabled")

    if settings.retention_days > 0:
        background_tasks.append(
            asyncio.create_task(_supervised(retention_loop, "retention_loop"))
        )
        logger.info(
            "Retention purge enabled (%s days, check every %sh)",
            settings.retention_days,
            settings.retention_check_hours,
        )

    if settings.auto_retrain_enabled:
        background_tasks.append(
            asyncio.create_task(_supervised(auto_retrain_loop, "auto_retrain_loop"))
        )
        logger.info(
            "Auto-retrain scheduler enabled (check every %sh)",
            settings.auto_retrain_check_hours,
        )

    yield

    for task in background_tasks:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

# ── CORS ───────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request logging + Prometheus counters ──────────────────────────────────────
class RequestLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        path = request.url.path
        registry.counter(
            "dharanetra_http_requests_total",
            "HTTP requests by method, route and status class",
            {
                "method": request.method,
                "route": path,
                "status": f"{response.status_code // 100}xx",
            },
        )
        if path not in ("/api/health", "/api/health/metrics"):
            logger.info(
                "%s %s -> %s (%.1f ms)",
                request.method,
                path,
                response.status_code,
                elapsed_ms,
            )
        return response


app.add_middleware(RequestLogMiddleware)


# ── Global error handler ───────────────────────────────────────────────────────
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Catch any unhandled exception and return a clean JSON error body
    instead of a raw Python traceback."""
    logger.exception(
        "Unhandled error on %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "detail": "An unexpected error occurred. Please try again or check the server logs.",
        },
    )


# ── Routers ────────────────────────────────────────────────────────────────────
for router in (
    health.router,
    facilities.router,
    sensors.router,
    operations.router,
    weather.router,
    forecast.router,
    water_quality.router,
    impact.router,
    events.router,
    models.router,
    simulator.router,
    twin.router,
    ingest.router,
):
    app.include_router(router, prefix="/api")