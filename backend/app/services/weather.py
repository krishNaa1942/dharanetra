"""Weather data fetching with a 5-minute in-memory TTL cache.

Every call to `fetch_current_weather()` checks the cache first.
On a cache hit the result is returned immediately (no network call).
On a miss the Open-Meteo API is fetched. If the network request fails
and a stale cached value exists it is returned as a graceful fallback
so that the forecast pipeline never blocks on a transient outage.
"""

import logging
import time
from datetime import datetime, timezone

import httpx

from app.config import settings

logger = logging.getLogger("dharanetra.weather")

BASE_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 5.0
CACHE_TTL_SECONDS = 300  # 5 minutes

_cache: dict = {
    "data": None,        # last successful API response
    "expires_at": 0.0,   # unix timestamp when the cached value expires
}


async def fetch_current_weather() -> dict | None:
    """Return current weather, using a 5-min cache with stale fallback on error."""
    now = time.monotonic()

    # ── Cache hit ──────────────────────────────────────────────────────────────
    if now < _cache["expires_at"] and _cache["data"] is not None:
        return _cache["data"]

    # ── Live fetch ─────────────────────────────────────────────────────────────
    params = {
        "latitude": settings.open_meteo_latitude,
        "longitude": settings.open_meteo_longitude,
        "current": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m",
        "timezone": "auto",
    }
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.get(BASE_URL, params=params)
            response.raise_for_status()
            payload = response.json()
        current = payload.get("current")
        _cache["data"] = current
        _cache["expires_at"] = now + CACHE_TTL_SECONDS
        return current
    except (httpx.HTTPError, ValueError) as exc:
        # ── Stale fallback ─────────────────────────────────────────────────────
        if _cache["data"] is not None:
            logger.warning(
                "Weather fetch failed (%s) — using stale cached data (age %.0fs)",
                exc,
                now - (_cache["expires_at"] - CACHE_TTL_SECONDS),
            )
            return _cache["data"]
        logger.warning("Weather fetch failed and no cached data available: %s", exc)
        return None


def current_weather_location() -> str:
    return f"{settings.open_meteo_latitude}, {settings.open_meteo_longitude}"


def retrieved_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def weather_cache_info() -> dict:
    """Return cache state for observability (used in /api/health)."""
    now = time.monotonic()
    expires_in = max(0.0, _cache["expires_at"] - now)
    return {
        "cached": _cache["data"] is not None,
        "expires_in_seconds": round(expires_in, 1) if _cache["data"] is not None else None,
    }