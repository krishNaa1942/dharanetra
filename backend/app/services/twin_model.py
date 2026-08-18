"""Twin model parameters (shared by the twin evaluator and calibration)."""

from dataclasses import dataclass

from app.config import settings


@dataclass(frozen=True)
class TwinParameters:
    makeup_tds_ppm: float = 250.0
    recirculation_lpm_per_mw: float = 30.0
    evaporation_fraction: float = 0.0056
    drift_fraction: float = 0.0005
    system_volume_l_per_mw: float = 250.0
    max_cycles: float = 15.0
    zld_processing_lpm_per_mw: float = 2.0
    tds_tolerance_pct: float = 8.0
    rising_slope_ppm_per_min: float = 0.5
    freshness_margin_seconds: int = 120
    trajectory_minutes: tuple[int, ...] = (30, 60, 120)


PARAMS = TwinParameters(freshness_margin_seconds=settings.twin_freshness_margin_seconds)
MODEL_NAME = "mass_balance_v1"

#: DB-stored overrides (everything except pure-runtime knobs).
CALIBRATABLE_FIELDS = (
    "makeup_tds_ppm",
    "recirculation_lpm_per_mw",
    "evaporation_fraction",
    "drift_fraction",
    "system_volume_l_per_mw",
    "max_cycles",
    "zld_processing_lpm_per_mw",
    "tds_tolerance_pct",
    "rising_slope_ppm_per_min",
)