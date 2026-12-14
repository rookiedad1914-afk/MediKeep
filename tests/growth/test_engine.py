from math import log, isclose

import pytest

from app.growth.engine import (
    chart_for, percentile_from_z, score, value_at_z, z_score,
)
from app.growth.tables import LMS, lms_at


def test_z_score_median_is_zero():
    lms = LMS(-0.3, 12.5, 0.11)
    assert z_score(lms.m, lms) == 0


def test_z_score_l_zero():
    lms = LMS(0, 10.0, 0.12)
    assert isclose(z_score(13.0, lms), log(13.0 / 10.0) / 0.12)


def test_who_boys_birth_sd_points():
    # WHO's SD table is rounded to 0.1 kg: the unrounded -2 SD is 2.46 kg, so
    # the published 2.5 kg lands at z = -1.90 (tolerance widened to cover it).
    assert score("weight", "M", 0, 2.46).z == pytest.approx(-2, abs=0.05)
    assert score("weight", "M", 0, 2.5).z == pytest.approx(-2, abs=0.11)
    assert score("weight", "M", 0, 4.4).z == pytest.approx(2, abs=0.05)


def test_value_at_z_roundtrip():
    for lms in (LMS(-0.3, 12.5, 0.11), LMS(0, 12.5, 0.11)):
        assert z_score(value_at_z(lms, 1.3), lms) == pytest.approx(1.3)


def test_percentile_from_z():
    assert percentile_from_z(0) == pytest.approx(50)
    assert percentile_from_z(1.6449) == pytest.approx(95, abs=0.01)


def test_chart_switch_at_24mo():
    assert chart_for("weight", 730) == "who_wfa"
    assert chart_for("weight", 731) == "cdc_wtage"
    assert chart_for("height", 730) == "who_lhfa"
    assert chart_for("height", 731) == "cdc_statage"
    assert chart_for("head", 1856) == "who_hcfa"
    assert chart_for("head", 1857) is None
    assert chart_for("wfl", 730) == "who_wfl"
    assert chart_for("wfl", 731) is None
    assert chart_for("bmi", 730) is None
    assert chart_for("bmi", 731) == "cdc_bmiage"
    assert chart_for("weight", 7305) is None


def test_under_24mo_height_uses_lhfa():
    assert score("height", "F", 400, 75.0).chart == "who_lhfa"


@pytest.mark.parametrize("z,flag", [(-2.0, "low"), (0.0, None), (2.0, "high")])
def test_flags(z, flag):
    lms = lms_at("who_wfa", "M", 365)
    assert score("weight", "M", 365, value_at_z(lms, z)).flag == flag


def test_out_of_table_returns_none():
    assert score("wfl", "M", 200, 8.0, length_cm=44.0) is None
    assert score("weight", "M", 7400, 60.0) is None


def test_wfl_requires_length():
    assert score("wfl", "M", 200, 8.0) is None
    assert score("wfl", "M", 200, 8.0, length_cm=70.0) is not None


def test_non_finite_returns_none():
    nan, inf = float("nan"), float("inf")
    assert score("weight", "M", 100, nan) is None
    assert score("weight", "M", 100, inf) is None
    assert score("weight", "M", 100, 0.0) is None
    assert score("weight", "M", 100, -3.0) is None
    assert score("wfl", "M", 200, 8.0, length_cm=nan) is None
    assert score("wfl", "M", 200, 8.0, length_cm=-1.0) is None


@pytest.mark.parametrize(
    "pct,flag",
    [(2.999, "low"), (3.0, None), (50.0, None), (97.0, None), (97.001, "high")],
)
def test_flag_boundaries_are_strict(pct, flag):
    from app.growth.engine import flag_for

    assert flag_for(pct) == flag


def test_score_at_p3_and_p97_edges():
    from statistics import NormalDist

    lms = lms_at("who_wfa", "F", 200)
    z3, z97 = NormalDist().inv_cdf(0.03), NormalDist().inv_cdf(0.97)
    eps = 1e-6
    assert score("weight", "F", 200, value_at_z(lms, z3 - eps)).flag == "low"
    assert score("weight", "F", 200, value_at_z(lms, z3 + eps)).flag is None
    assert score("weight", "F", 200, value_at_z(lms, z97 - eps)).flag is None
    assert score("weight", "F", 200, value_at_z(lms, z97 + eps)).flag == "high"
