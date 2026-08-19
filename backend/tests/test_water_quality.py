from app.services.water_quality import (
    BALANCED,
    CORROSIVE,
    HIGH_RISK,
    SAFE,
    SCALE_FORMING,
    TREATMENT,
    UNSAFE,
    assess_water_quality,
    lsi_rsi,
)

KNOWN_PH = 7.6
KNOWN_TDS = 1000.0
KNOWN_TEMP = 32.0
KNOWN_HARDNESS = 200.0
KNOWN_ALKALINITY = 100.0


def test_clean_water_scores_safe() -> None:
    assessment = assess_water_quality(ph=7.4, tds=850.0, orp=300.0, conductivity=1.7, temperature=30.0)
    assert assessment.score >= 85.0
    assert assessment.band == SAFE


def test_high_tds_scores_unsafe() -> None:
    assessment = assess_water_quality(ph=7.2, tds=2100.0, orp=230.0, conductivity=4.2, temperature=32.0)
    assert assessment.score < 40.0
    assert assessment.band == UNSAFE


def test_mid_tds_scores_treatment() -> None:
    assessment = assess_water_quality(ph=7.3, tds=1300.0, orp=260.0, conductivity=2.6, temperature=31.0)
    assert 65.0 <= assessment.score < 85.0
    assert assessment.band == TREATMENT


def test_poor_orp_scores_high_risk() -> None:
    assessment = assess_water_quality(ph=7.1, tds=1600.0, orp=190.0, conductivity=3.2, temperature=44.0)
    assert 40.0 <= assessment.score < 65.0
    assert assessment.band == HIGH_RISK


def test_score_clamped_to_100() -> None:
    assessment = assess_water_quality(ph=7.5, tds=700.0, orp=340.0, conductivity=1.4, temperature=26.0)
    assert assessment.score == 100.0
    assert assessment.band == SAFE


def test_conductivity_not_scored() -> None:
    """Conductivity is a TDS proxy; scoring it double-counts dissolved solids."""
    low_cond = assess_water_quality(ph=7.4, tds=850.0, orp=300.0, conductivity=1.7, temperature=30.0)
    high_cond = assess_water_quality(ph=7.4, tds=850.0, orp=300.0, conductivity=4.5, temperature=30.0)
    assert "conductivity" not in low_cond.components
    assert low_cond.score == high_cond.score


def test_consistency_check_flags_disagreeing_meters() -> None:
    ok = assess_water_quality(ph=7.4, tds=1700.0, orp=300.0, conductivity=2.5, temperature=30.0)
    assert ok.checks[0]["status"] == "OK"
    bad = assess_water_quality(ph=7.4, tds=1700.0, orp=300.0, conductivity=1.0, temperature=30.0)
    assert bad.checks[0]["status"] == "WARNING"


def test_lsi_rsi_balanced_water() -> None:
    indices = lsi_rsi(KNOWN_PH, KNOWN_TDS, KNOWN_TEMP, KNOWN_HARDNESS, KNOWN_ALKALINITY)
    assert indices["tendency"] == BALANCED
    assert indices["rsi"] > 6.0
    assert -0.3 <= indices["lsi"] <= 0.3


def test_lsi_rsi_scale_and_corrosive() -> None:
    scale = lsi_rsi(9.0, KNOWN_TDS, KNOWN_TEMP, KNOWN_HARDNESS, KNOWN_ALKALINITY)
    assert scale["lsi"] > 1.0
    assert scale["tendency"] == SCALE_FORMING
    corrosive = lsi_rsi(6.0, KNOWN_TDS, KNOWN_TEMP, KNOWN_HARDNESS, KNOWN_ALKALINITY)
    assert corrosive["lsi"] < -1.0
    assert corrosive["tendency"] == CORROSIVE


def test_stability_component_when_lab_values_present() -> None:
    with_lab = assess_water_quality(
        ph=7.4,
        tds=850.0,
        orp=300.0,
        conductivity=1.7,
        temperature=30.0,
        calcium_hardness_mgl=300.0,
        alkalinity_mgl=150.0,
    )
    assert "stability" in with_lab.components
    assert with_lab.indices is not None
    assert with_lab.indices["tendency"] in (BALANCED, SCALE_FORMING, CORROSIVE)


def test_stability_misses_when_lab_values_absent() -> None:
    without_lab = assess_water_quality(ph=7.4, tds=850.0, orp=300.0, conductivity=1.7, temperature=30.0)
    assert "stability" not in without_lab.components
    assert without_lab.indices is None
    assert without_lab.score >= 85.0


def test_severe_scaling_drags_score() -> None:
    scale_water = assess_water_quality(
        ph=9.0,
        tds=850.0,
        orp=300.0,
        conductivity=1.7,
        temperature=30.0,
        calcium_hardness_mgl=300.0,
        alkalinity_mgl=150.0,
    )
    assert "stability" in scale_water.components
    assert scale_water.components["stability"] < 0.5
    assert scale_water.score < 85.0