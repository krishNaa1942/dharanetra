import asyncio
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.api import (
    events,
    facilities,
    forecast,
    health,
    impact,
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    run_migrations()
    background_tasks = []
    if settings.mqtt_enabled:
        background_tasks.append(asyncio.create_task(mqtt_watchdog()))
        logger.info("MQTT subscriber enabled")
    if settings.retention_days > 0:
        background_tasks.append(asyncio.create_task(retention_loop()))
        logger.info("Retention purge enabled (%s days)", settings.retention_days)
    if settings.auto_retrain_enabled:
        background_tasks.append(asyncio.create_task(auto_retrain_loop()))
        logger.info("Auto-retrain scheduler enabled (check every %s h)", settings.auto_retrain_check_hours)
    yield
    for task in background_tasks:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class RequestLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        route = request.scope.get("route")
        path = route.path if route else request.url.path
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
            logger.info("%s %s -> %s (%.1f ms)", request.method, path, response.status_code, elapsed_ms)
        return response


app.add_middleware(RequestLogMiddleware)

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
):
    app.include_router(router, prefix="/api")