from app.services.water_quality import (
    HIGH_RISK,
    SAFE,
    TREATMENT,
    UNSAFE,
    assess_water_quality,
)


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