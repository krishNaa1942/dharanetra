from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ModelVersion
from app.services import forecast as forecast_service
from app.services.model_retrain import RetrainUnavailable, retrain

router = APIRouter(prefix="/models", tags=["models"])


@router.get("")
def model_overview(db: Session = Depends(get_db)) -> dict:
    history = list(
        db.scalars(
            select(ModelVersion).order_by(ModelVersion.trained_at.desc(), ModelVersion.id.desc())
        )
    )
    current = None
    try:
        metadata = forecast_service._load_artifacts()["metadata"]
        current = {
            "model_version": metadata["model_version"],
            "trained_at": metadata["trained_at"],
            "metrics": metadata["metrics"],
            "source": metadata.get("source", "curated_dataset"),
            "schema_version": metadata.get("schema_version", 1),
            "grid_minutes": metadata.get("grid_minutes"),
            "horizons": metadata.get("horizons", {}),
            "baseline_persistence": metadata.get("baseline_persistence", {}),
            "feature_importance": metadata.get("feature_importance", {}),
        }
    except forecast_service.ForecastUnavailable:
        pass
    return {
        "current": current,
        "history": [
            {
                "model_version": entry.model_version,
                "trained_at": entry.trained_at.isoformat(),
                "train_rows": entry.train_rows,
                "test_rows": entry.test_rows,
                "demand_mae": entry.demand_mae,
                "demand_r2": entry.demand_r2,
                "cooling_mae": entry.cooling_mae,
                "promoted": entry.promoted,
                "reason": entry.reason,
            }
            for entry in history
        ],
    }


@router.post("/retrain")
def retrain_model(db: Session = Depends(get_db)) -> dict:
    """Fit on live operational readings and promote only if meaningfully better."""
    try:
        return retrain(db)
    except RetrainUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc