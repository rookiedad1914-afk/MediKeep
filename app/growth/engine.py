"""LMS percentile engine: chart selection, z-scores and percentiles."""

from dataclasses import dataclass
from math import erf, exp, isfinite, log, sqrt
from typing import Literal

from app.growth.tables import LMS, ChartId, Sex, lms_at

Measure = Literal["weight", "height", "head", "wfl", "bmi"]

_WHO_MAX_DAYS = 730  # 24 months = 731 days -> CDC from 731
_CDC_MAX_DAYS = 7305  # 20 y; no chart at or beyond this
_HEAD_MAX_DAYS = 1856
_DAYS_PER_MONTH = 30.4375


def z_score(x: float, lms: LMS) -> float:
    if lms.l == 0:
        return log(x / lms.m) / lms.s
    return ((x / lms.m) ** lms.l - 1) / (lms.l * lms.s)


def percentile_from_z(z: float) -> float:
    return 0.5 * (1 + erf(z / sqrt(2))) * 100


def value_at_z(lms: LMS, z: float) -> float:
    if lms.l == 0:
        return lms.m * exp(lms.s * z)
    return lms.m * (1 + lms.l * lms.s * z) ** (1 / lms.l)


def chart_for(measure: Measure, age_days: int) -> ChartId | None:
    if age_days < 0:
        return None
    young = age_days <= _WHO_MAX_DAYS
    cdc = _WHO_MAX_DAYS < age_days < _CDC_MAX_DAYS
    if measure == "weight":
        return "who_wfa" if young else "cdc_wtage" if cdc else None
    if measure == "height":
        return "who_lhfa" if young else "cdc_statage" if cdc else None
    if measure == "head":
        return "who_hcfa" if age_days <= _HEAD_MAX_DAYS else None
    if measure == "wfl":
        return "who_wfl" if young else None
    if measure == "bmi":
        return "cdc_bmiage" if cdc else None
    return None


@dataclass(frozen=True)
class Score:
    chart: ChartId
    z: float
    percentile: float
    flag: Literal["low", "high"] | None


def flag_for(pct: float) -> Literal["low", "high"] | None:
    """Strict bounds: exactly P3 or P97 is not flagged."""
    return "low" if pct < 3 else "high" if pct > 97 else None


def _valid(v: float | None) -> bool:
    return v is not None and isfinite(v) and v > 0


def score(
    measure: Measure,
    sex: Sex,
    age_days: int,
    value: float,
    length_cm: float | None = None,
) -> Score | None:
    if not _valid(value):
        return None
    chart = chart_for(measure, age_days)
    if chart is None:
        return None
    if chart == "who_wfl":
        if not _valid(length_cm):
            return None
        x = length_cm
    elif chart.startswith("cdc_"):
        x = age_days / _DAYS_PER_MONTH
    else:
        x = age_days
    lms = lms_at(chart, sex, x)
    if lms is None:
        return None
    z = z_score(value, lms)
    pct = percentile_from_z(z)
    return Score(chart, z, pct, flag_for(pct))
