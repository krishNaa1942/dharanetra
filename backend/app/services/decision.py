from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import (
    Decision,
    DecisionType,
    EventStatus,
    EventType,
    OperationalReading,
    SensorReading,
    WaterEvent,
)
from app.services.water_quality import (
    HIGH_RISK,
    SAFE,
    TREATMENT,
    UNSAFE,
    assess_water_quality,
    band_for_score,
)

RECOVERY_VOLUME_PERCENT = 65.0


class NoQualityData(Exception):
    pass


def _decision_event_type(decision: DecisionType) -> EventType:
    mapping = {
        DecisionType.REUSE: EventType.WATER_REUSED,
        DecisionType.RO: EventType.RO_TREATMENT,
        DecisionType.ZLD: EventType.ZLD,
        DecisionType.BLOCK: EventType.DISCHARGE,
    }
    return mapping[decision]


def _confidence(score: float, band: str) -> float:
    if band == SAFE:
        margin = 100.0 - score
    elif band == UNSAFE:
        margin = 40.0 - score
    else:
        lower = 65.0 if band == TREATMENT else 40.0
        margin = min(score - lower, (84.0 if band == TREATMENT else 64.0) - score)
    return round(min(0.98, max(0.5, 0.98 - margin * 0.005)), 2)


def make_reuse_decision(
    danger_zone: bool, quality, cooling_load: float, stp_share: float
) -> tuple[DecisionType, str]:
    if quality.band == UNSAFE:
        return DecisionType.BLOCK, (
            "Water quality score %.1f is outside prototype thresholds. "
            "Reuse blocked; route blowdown stream to ZLD/treatment." % quality.score
        )
    if quality.band == HIGH_RISK:
        return DecisionType.RO, (
            "Water quality score %.1f carries elevated risk. Route to RO treatment." % quality.score
        )
    if quality.band == TREATMENT:
        return DecisionType.RO, (
            "Water quality score %.1f is below reuse threshold. "
            "Route to RO treatment before reuse." % quality.score
        )
    reason = "Water quality score %.1f within reuse thresholds. " % quality.score
    if stp_share < 0.35:
        reason += "STP supply constrained (%.0f%%); blend freshwater for remaining demand." % (
            stp_share * 100
        )
    else:
        reason += "Reclaimed supply available (%.0f%%); recommend REUSE." % (stp_share * 100)
    if cooling_load >= 90:
        reason += " Cooling demand high; prioritize reclaimed allocation."
    return DecisionType.REUSE, reason


def _build_evaluation(
    db: Session, facility_id: int, danger_zone: bool = False
) -> dict:
    sensor = (
        db.query(SensorReading)
        .filter(SensorReading.facility_id == facility_id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .first()
    )
    if sensor is None:
        raise NoQualityData("No sensor readings for facility. Seed data first with the sensor simulator.")

    operations = (
        db.query(OperationalReading)
        .filter(OperationalReading.facility_id == facility_id)
        .order_by(OperationalReading.timestamp.desc(), OperationalReading.id.desc())
        .first()
    )
    cooling_load = operations.cooling_load if operations else 60.0
    stp_share = (operations.stp_water_available / 100.0) if operations else 0.7

    quality = assess_water_quality(
        sensor.ph,
        sensor.tds,
        sensor.orp,
        sensor.conductivity,
        sensor.temperature,
        sensor.calcium_hardness_mgl,
        sensor.alkalinity_mgl,
    )
    decision_type, reason = make_reuse_decision(danger_zone, quality, cooling_load, stp_share)
    confidence = _confidence(quality.score, quality.band)

    return {
        "facility_id": facility_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "water_quality_score": quality.score,
        "quality_band": quality.band,
        "components": quality.components,
        "indices": quality.indices,
        "checks": quality.checks,
        "decision": decision_type.value,
        "reason": reason,
        "confidence": confidence,
        "context": {
            "cooling_load": cooling_load,
            "stp_share": round(stp_share * 100.0, 1),
            "tds": sensor.tds,
            "orp": sensor.orp,
            "ph": sensor.ph,
            "blowdown_rate": sensor.blowdown_rate,
        },
        "event": {"type": _decision_event_type(decision_type).value, "volume_l_min": sensor.flow_rate},
        "_sensor": sensor,
    }


def latest_decision(db: Session, facility_id: int, danger_zone: bool = False) -> dict:
    """Read-only evaluation from the latest telemetry. Writes nothing."""
    evaluation = _build_evaluation(db, facility_id, danger_zone)
    return {key: value for key, value in evaluation.items() if not key.startswith("_")}


def _aware_iso(ts: datetime) -> str:
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.isoformat()


def _replay_decision(db: Session, facility_id: int, decision: Decision) -> dict:
    """Rebuild an evaluation response from a persisted decision (idempotent retry)."""
    evaluation = _build_evaluation(db, facility_id)
    evaluation["timestamp"] = _aware_iso(decision.timestamp)
    evaluation["water_quality_score"] = decision.water_quality_score
    evaluation["quality_band"] = band_for_score(decision.water_quality_score)
    evaluation["decision"] = decision.decision.value
    evaluation["reason"] = decision.reason
    evaluation["confidence"] = decision.confidence
    evaluation.pop("_sensor", None)
    return evaluation


def evaluate_and_decide(
    db: Session,
    facility_id: int,
    danger_zone: bool = False,
    request_id: str | None = None,
) -> dict:
    """Evaluate and persist a Decision row plus its ledger event.

    When `request_id` is given and a decision with that id already exists, the
    persisted decision is replayed without writing anything new (idempotent).
    """
    if request_id:
        existing = db.query(Decision).filter(Decision.request_id == request_id).first()
        if existing is not None:
            return _replay_decision(db, facility_id, existing)

    evaluation = _build_evaluation(db, facility_id, danger_zone)
    sensor = evaluation.pop("_sensor")

    decision = Decision(
        facility_id=facility_id,
        timestamp=datetime.now(timezone.utc),
        request_id=request_id,
        water_quality_score=evaluation["water_quality_score"],
        decision=DecisionType(evaluation["decision"]),
        reason=evaluation["reason"],
        confidence=evaluation["confidence"],
    )
    db.add(decision)
    event = WaterEvent(
        facility_id=facility_id,
        event_type=_decision_event_type(DecisionType(evaluation["decision"])),
        timestamp=decision.timestamp,
        volume=round(sensor.flow_rate * 60.0, 1),
        status=EventStatus.COMPLETED,
    )
    db.add(event)
    db.commit()
    db.refresh(decision)
    db.refresh(event)

    evaluation["timestamp"] = _aware_iso(decision.timestamp)

    return evaluation