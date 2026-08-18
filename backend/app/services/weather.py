from datetime import datetime, timezone

import httpx

from app.config import settings

BASE_URL = "https://api.open-meteo.com/v1/forecast"
TIMEOUT_SECONDS = 5.0


async def fetch_current_weather() -> dict | None:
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
        return payload.get("current")
    except (httpx.HTTPError, ValueError):
        return None


def current_weather_location() -> str:
    return f"{settings.open_meteo_latitude}, {settings.open_meteo_longitude}"


def retrieved_at() -> str:
    return datetime.now(timezone.utc).isoformat()