from dataclasses import dataclass

SAFE = "SAFE"
TREATMENT = "TREATMENT"
HIGH_RISK = "HIGH_RISK"
UNSAFE = "UNSAFE"

WEIGHTS = {"tds": 0.35, "orp": 0.25, "ph": 0.2, "conductivity": 0.1, "temperature": 0.1}

BAND_NOTES = {
    SAFE: "Within prototype reuse thresholds. Recommend REUSE.",
    TREATMENT: "Below reuse thresholds. Recommend treatment (RO) before reuse.",
    HIGH_RISK: "Elevated contaminant risk. Route to treatment; reuse not recommended.",
    UNSAFE: "Outside prototype thresholds. Block reuse; route to ZLD/treatment.",
}

BAND_LEVELS = [
    (85.0, SAFE),
    (65.0, TREATMENT),
    (40.0, HIGH_RISK),
    (0.0, UNSAFE),
]


@dataclass(frozen=True)
class QualityAssessment:
    score: float
    band: str
    components: dict[str, float]
    note: str


def _tds_score(tds: float) -> float:
    if tds <= 1000:
        return 1.0
    if tds <= 1200:
        return 1.0 - (tds - 1000) / 666.67
    if tds <= 1500:
        return 0.7 - (tds - 1200) / 1000.0
    if tds <= 2000:
        return 0.35 - (tds - 1500) / 2173.9
    return 0.12 - min(0.07, (tds - 2000) / 3000.0)


def _orp_score(orp: float) -> float:
    if orp >= 280:
        return 1.0
    if orp >= 250:
        return 0.9 - (280 - orp) * 0.003
    if orp >= 200:
        return 0.75 - (250 - orp) * 0.005
    return 0.5 - (200 - orp) * 0.004


def _ph_score(ph: float) -> float:
    if 7.0 <= ph <= 8.0:
        return 1.0
    if 6.5 <= ph < 7.0 or 8.0 < ph <= 8.5:
        return 0.85
    if 5.5 <= ph < 6.5 or 8.5 < ph <= 9.0:
        return 0.5
    return 0.2


def _conductivity_score(conductivity: float) -> float:
    if conductivity <= 2.5:
        return 1.0
    if conductivity <= 3.5:
        return 1.0 - (conductivity - 2.5) / 4.0
    if conductivity <= 5.0:
        return 0.75 - (conductivity - 3.5) / 6.0
    return 0.5 - min(0.3, (conductivity - 5.0) / 10.0)


def _temperature_score(temperature: float) -> float:
    if temperature <= 35:
        return 1.0
    if temperature <= 45:
        return 1.0 - (temperature - 35) / 40.0
    return 0.65 - min(0.45, (temperature - 45) / 60.0)


def component_scores(ph: float, tds: float, orp: float, conductivity: float, temperature: float) -> dict:
    return {
        "tds": round(max(0.0, _tds_score(tds)), 3),
        "orp": round(max(0.0, _orp_score(orp)), 3),
        "ph": round(max(0.0, _ph_score(ph)), 3),
        "conductivity": round(max(0.0, _conductivity_score(conductivity)), 3),
        "temperature": round(max(0.0, _temperature_score(temperature)), 3),
    }


def band_for_score(score: float) -> str:
    return next(name for level, name in BAND_LEVELS if score >= level)


def assess_water_quality(
    ph: float, tds: float, orp: float, conductivity: float, temperature: float
) -> QualityAssessment:
    components = component_scores(ph, tds, orp, conductivity, temperature)
    weighted = sum(components[name] * WEIGHTS[name] for name in WEIGHTS)
    worst = min(components.values())
    score = round(min(100.0, 100.0 * (0.6 * weighted + 0.4 * worst)), 1)
    band = band_for_score(score)
    return QualityAssessment(
        score=score,
        band=band,
        components=components,
        note=BAND_NOTES[band],
    )