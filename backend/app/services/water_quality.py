"""Water-quality scoring for reuse decisions.

Components (weighted, renormalised over whichever are available):

- tds         0.40   dissolved solids (the reuse-limiting parameter)
- orp         0.20   disinfection residual
- ph          0.20   pH range
- temperature 0.10   thermal suitability
- stability   0.10   LSI/RSI scaling-corrosion balance (only when the
                      panel reports calcium hardness + alkalinity)

Conductivity is deliberately NOT scored: it is a proxy for the same
dissolved solids TDS already measures (double-counting), and the two
meters can disagree wildly. It is surfaced as a consistency check
instead.
"""

from dataclasses import dataclass
from math import log10

SAFE = "SAFE"
TREATMENT = "TREATMENT"
HIGH_RISK = "HIGH_RISK"
UNSAFE = "UNSAFE"

WEIGHTS = {"tds": 0.4, "orp": 0.2, "ph": 0.2, "temperature": 0.1, "stability": 0.1}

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

SCALE_FORMING = "SCALE_FORMING"
BALANCED = "BALANCED"
CORROSIVE = "CORROSIVE"


@dataclass(frozen=True)
class QualityAssessment:
    score: float
    band: str
    components: dict[str, float]
    note: str
    indices: dict | None = None
    checks: list[dict] | None = None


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


def _temperature_score(temperature: float) -> float:
    if temperature <= 35:
        return 1.0
    if temperature <= 45:
        return 1.0 - (temperature - 35) / 40.0
    return 0.65 - min(0.45, (temperature - 45) / 60.0)


def lsi_rsi(
    ph: float, tds: float, temperature: float, calcium_hardness_mgl: float, alkalinity_mgl: float
) -> dict:
    """Langelier Saturation Index / Ryznar Stability Index (CaCO3, as CaCO3).

    pHs = 9.3 + A + B - C - D (Langelier); LSI = pH - pHs; RSI = 2*pHs - pH.
    LSI > 0 scale-forming, < 0 corrosive; RSI < 6.2 scale, > 6.8 corrosive.
    """
    a = (log10(max(tds, 1.0)) - 1.0) / 10.0
    b = -13.12 * log10(temperature + 273.0) + 34.55
    c = log10(max(calcium_hardness_mgl, 1.0)) - 0.4
    d = log10(max(alkalinity_mgl, 1.0))
    phs = 9.3 + a + b - c - d
    lsi = ph - phs
    rsi = 2.0 * phs - ph
    if lsi > 0.3:
        tendency = SCALE_FORMING
    elif lsi < -0.3:
        tendency = CORROSIVE
    else:
        tendency = BALANCED
    return {
        "lsi": round(lsi, 3),
        "rsi": round(rsi, 2),
        "phs": round(phs, 3),
        "tendency": tendency,
    }


def _stability_score(indices: dict) -> float:
    lsi = indices["lsi"]
    if abs(lsi) <= 0.3:
        return 1.0
    if abs(lsi) >= 1.5:
        return 0.2
    return 1.0 - (abs(lsi) - 0.3) / 1.5


def _tds_conductivity_check(tds: float, conductivity: float) -> dict:
    """Flag gross disagreement between the TDS and conductivity meters."""
    if conductivity <= 0:
        return {"name": "tds_conductivity", "status": "OK", "message": "No conductivity reading"}
    factor = tds / (conductivity * 1000.0)
    if 0.4 <= factor <= 0.9:
        return {
            "name": "tds_conductivity",
            "status": "OK",
            "message": f"TDS/conductivity ratio {factor:.2f} within expected 0.4-0.9",
        }
    return {
        "name": "tds_conductivity",
        "status": "WARNING",
        "message": (
            f"TDS/conductivity ratio {factor:.2f} outside expected 0.4-0.9 - "
            "meters disagree, verify calibration"
        ),
    }


def component_scores(
    ph: float,
    tds: float,
    orp: float,
    conductivity: float,
    temperature: float,
    calcium_hardness_mgl: float | None = None,
    alkalinity_mgl: float | None = None,
) -> tuple[dict, dict | None, list[dict]]:
    components = {
        "tds": round(max(0.0, _tds_score(tds)), 3),
        "orp": round(max(0.0, _orp_score(orp)), 3),
        "ph": round(max(0.0, _ph_score(ph)), 3),
        "temperature": round(max(0.0, _temperature_score(temperature)), 3),
    }
    indices = None
    if calcium_hardness_mgl and alkalinity_mgl and calcium_hardness_mgl > 0 and alkalinity_mgl > 0:
        indices = lsi_rsi(ph, tds, temperature, calcium_hardness_mgl, alkalinity_mgl)
        components["stability"] = round(max(0.0, _stability_score(indices)), 3)
    checks = [_tds_conductivity_check(tds, conductivity)]
    return components, indices, checks


def band_for_score(score: float) -> str:
    return next(name for level, name in BAND_LEVELS if score >= level)


def assess_water_quality(
    ph: float,
    tds: float,
    orp: float,
    conductivity: float,
    temperature: float,
    calcium_hardness_mgl: float | None = None,
    alkalinity_mgl: float | None = None,
) -> QualityAssessment:
    components, indices, checks = component_scores(
        ph, tds, orp, conductivity, temperature, calcium_hardness_mgl, alkalinity_mgl
    )
    available = [name for name in WEIGHTS if name in components]
    total_weight = sum(WEIGHTS[name] for name in available)
    weighted = sum(components[name] * WEIGHTS[name] for name in available) / total_weight
    worst = min(components.values())
    score = round(min(100.0, 100.0 * (0.6 * weighted + 0.4 * worst)), 1)
    band = band_for_score(score)
    return QualityAssessment(
        score=score,
        band=band,
        components=components,
        note=BAND_NOTES[band],
        indices=indices,
        checks=checks,
    )