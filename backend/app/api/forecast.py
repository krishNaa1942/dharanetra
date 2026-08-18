from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.forecast import ForecastUnavailable, NoOperationalData, generate_demand_forecast
from app.services.verification import forecast_accuracy

router = APIRouter(prefix="/forecast", tags=["forecast"])


@router.get("/demand")
async def demand_forecast(
    facility_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return await generate_demand_forecast(db, facility_id)
    except NoOperationalData as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ForecastUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/accuracy")
def accuracy(
    facility_id: int = Query(..., ge=1),
    hours: int = Query(48, ge=1, le=168),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> dict:
    """Actual vs predicted for recent forecasts, with live MAE/RMSE and drift status."""
    return forecast_accuracy(db, facility_id, hours=hours, limit=limit)