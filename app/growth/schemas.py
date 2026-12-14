"""Pydantic schemas for the growth API."""

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, model_validator

ChartName = Literal[
    "who_wfa", "who_lhfa", "who_hcfa", "who_wfl", "cdc_wtage", "cdc_statage", "cdc_bmiage"
]


class ScoreOut(BaseModel):
    chart: ChartName
    z: float
    percentile: float
    flag: Optional[Literal["low", "high"]] = None


class Point(BaseModel):
    value: float
    unit: str
    measured_on: date
    score: Optional[ScoreOut] = None


class Latest(BaseModel):
    weight: Optional[Point] = None
    height: Optional[Point] = None
    head: Optional[Point] = None
    wfl: Optional[Point] = None
    bmi: Optional[Point] = None


class HistoryRow(BaseModel):
    measured_on: date
    age_days: int
    weight_kg: Optional[float] = None
    height_cm: Optional[float] = None
    head_cm: Optional[float] = None
    bmi: Optional[float] = None
    scores: dict[str, Optional[ScoreOut]]
    vitals_ids: list[int]
    head_measurement_id: Optional[int] = None
    height_measurement_id: Optional[int] = None


class GrowthSummary(BaseModel):
    eligible: bool
    sex: Optional[Literal["M", "F"]] = None
    age_days: int
    latest: Latest
    history: list[HistoryRow]


class SexIn(BaseModel):
    sex: Literal["M", "F"]


class MeasurementIn(BaseModel):
    measured_on: date
    # Bounds mirror upstream vitals limits (1-992 lb, 12-108 in), in metric.
    weight_kg: Optional[float] = None
    height_cm: Optional[float] = None
    head_cm: Optional[float] = None

    @model_validator(mode="after")
    def _check(self):
        if self.weight_kg is None and self.height_cm is None and self.head_cm is None:
            raise ValueError("Provide at least one of weight_kg, height_cm, head_cm")
        for name, v, lo, hi in (
            ("weight_kg", self.weight_kg, 0.46, 449.0),
            ("height_cm", self.height_cm, 30.5, 274.0),
            ("head_cm", self.head_cm, 10.0, 100.0),
        ):
            if v is not None and not (lo <= v <= hi):
                raise ValueError(f"{name} must be between {lo} and {hi}")
        return self


class MeasurementResult(BaseModel):
    vitals_id: Optional[int] = None
    vitals_duplicate: bool
    head_measurement_id: Optional[int] = None
    height_measurement_id: Optional[int] = None


class MeasurementPatch(BaseModel):
    head_cm: Optional[float] = None
    measured_on: Optional[date] = None

    @model_validator(mode="after")
    def _check(self):
        if self.head_cm is None and self.measured_on is None:
            raise ValueError("Provide head_cm and/or measured_on")
        if self.head_cm is not None and not (10.0 <= self.head_cm <= 100.0):
            raise ValueError("head_cm must be between 10.0 and 100.0")
        return self


class HeightPatch(BaseModel):
    height_cm: Optional[float] = None
    measured_on: Optional[date] = None

    @model_validator(mode="after")
    def _check(self):
        if self.height_cm is None and self.measured_on is None:
            raise ValueError("Provide height_cm and/or measured_on")
        if self.height_cm is not None and not (30.5 <= self.height_cm <= 274.0):
            raise ValueError("height_cm must be between 30.5 and 274.0")
        return self


class CurvePoint(BaseModel):
    x: float
    values: list[float]


class CurvesOut(BaseModel):
    chart: ChartName
    x_unit: Literal["days", "months", "cm"]
    percentiles: list[int]
    points: list[CurvePoint]
