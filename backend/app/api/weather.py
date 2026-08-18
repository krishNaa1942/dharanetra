from fastapi import APIRouter

from app.services.weather import (
    current_weather_location,
    fetch_current_weather,
    retrieved_at,
)

router = APIRouter(prefix="/weather", tags=["weather"])


@router.get("/current")
async def current_weather() -> dict:
    return {
        "source": "open-meteo",
        "location": current_weather_location(),
        "retrieved_at": retrieved_at(),
        "current": await fetch_current_weather(),
    }