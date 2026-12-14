"""Growth business logic: history assembly, scoring, writes, curves."""

from datetime import date, datetime, time, timedelta, timezone
from math import ceil, floor, isfinite
from statistics import NormalDist
from typing import Optional

from sqlalchemy.orm import Session

from app.api.deps import BusinessLogicException, NotFoundException
from app.core.utils.datetime_utils import get_facility_timezone, get_facility_today
from app.crud.vitals import vitals as vitals_crud
from app.growth.engine import score, value_at_z
from app.growth.models import GrowthMeasurement, GrowthProfile
from app.growth.schemas import MeasurementIn, MeasurementPatch
from app.growth.sex import resolve_sex
from app.growth.tables import chart_range, lms_at
from app.models.clinical import Vitals
from app.models.patient import Patient
from app.schemas.vitals import VitalsCreate

LB_PER_KG = 1 / 0.45359237
KG_PER_LB = 0.45359237
CM_PER_IN = 2.54
ELIGIBLE_BELOW_DAYS = 7305
_TOL = 0.01
GROWTH_SOURCE = "growth"  # import_source tag on vitals rows this module inserts
_WHO_MAX_DAYS = 730


def _local_date(utc_naive: datetime) -> date:
    """Facility-local calendar date of a naive-UTC vitals timestamp."""
    return (
        utc_naive.replace(tzinfo=timezone.utc)
        .astimezone(get_facility_timezone())
        .date()
    )


def _local_to_utc_naive(local_naive: datetime) -> datetime:
    return (
        local_naive.replace(tzinfo=get_facility_timezone())
        .astimezone(timezone.utc)
        .replace(tzinfo=None)
    )

WHO_PERCENTILES = [3, 15, 50, 85, 97]
CDC_PERCENTILES = [3, 5, 10, 25, 50, 75, 90, 95, 97]
_X_UNIT = {
    "who_wfa": "days", "who_lhfa": "days", "who_hcfa": "days", "who_wfl": "cm",
    "cdc_wtage": "months", "cdc_statage": "months", "cdc_bmiage": "months",
}
_UNITS = {"weight": "kg", "height": "cm", "head": "cm", "wfl": "kg", "bmi": "kg/m2"}


def get_patient(db: Session, patient_id: int) -> Patient:
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if patient is None:
        raise NotFoundException(resource="Patient")
    return patient


def age_days(patient: Patient, on: date) -> int:
    return (on - patient.birth_date).days


def is_eligible(patient: Patient) -> bool:
    return age_days(patient, get_facility_today()) < ELIGIBLE_BELOW_DAYS


def require_eligible(patient: Patient) -> None:
    if not is_eligible(patient):
        raise BusinessLogicException(
            message="Growth charts are only available for patients under 20 years"
        )


def _profile_sex(db: Session, patient_id: int) -> Optional[str]:
    prof = db.query(GrowthProfile).filter_by(patient_id=patient_id).first()
    return prof.sex if prof else None


def set_sex(db: Session, patient: Patient, sex: str) -> None:
    require_eligible(patient)
    prof = db.query(GrowthProfile).filter_by(patient_id=patient.id).first()
    if prof is None:
        db.add(GrowthProfile(patient_id=patient.id, sex=sex))
    else:
        prof.sex = sex
    db.commit()


def _score_dict(s):
    if s is None:
        return None
    return {"chart": s.chart, "z": s.z, "percentile": s.percentile, "flag": s.flag}


def build_summary(db: Session, patient: Patient) -> dict:
    sex = resolve_sex(patient.gender, _profile_sex(db, patient.id))
    today_age = age_days(patient, get_facility_today())

    # date -> measure -> (sort key, value, id)
    days: dict[date, dict] = {}

    def slot(d: date) -> dict:
        return days.setdefault(
            d, {"w": None, "h": None, "hc": None, "vitals_ids": [], "head_id": None}
        )

    rows = (
        db.query(Vitals)
        .filter(Vitals.patient_id == patient.id)
        .filter((Vitals.weight.isnot(None)) | (Vitals.height.isnot(None)))
        .all()
    )
    for v in rows:
        own_height = v.height is not None and v.import_source == GROWTH_SOURCE
        if v.weight is None and not own_height:
            continue
        s = slot(_local_date(v.recorded_date))
        key = (v.recorded_date, v.id)
        counted = False
        if v.weight is not None:
            counted = True
            if s["w"] is None or key > s["w"][0]:
                s["w"] = (key, v.weight * KG_PER_LB)
        # Upstream's form copies the profile height into every reading, so only
        # heights this module wrote are trusted.
        if v.height is not None and v.import_source == GROWTH_SOURCE:
            counted = True
            if s["h"] is None or key > s["h"][0]:
                s["h"] = (key, v.height * CM_PER_IN)
        if counted:
            s["vitals_ids"].append(v.id)
    for m in db.query(GrowthMeasurement).filter_by(patient_id=patient.id).all():
        s = slot(m.measured_on)
        key = (m.created_at or datetime.min, m.id)
        if s["hc"] is None or key > s["hc"][0]:
            s["hc"] = (key, m.head_circumference_cm)
            s["head_id"] = m.id

    history = []
    for d in sorted(days):
        s = days[d]
        w = s["w"][1] if s["w"] else None
        h = s["h"][1] if s["h"] else None
        hc = s["hc"][1] if s["hc"] else None
        age = age_days(patient, d)
        bmi = w / (h / 100) ** 2 if w and h else None
        scores = {k: None for k in ("weight", "height", "head", "wfl", "bmi")}
        if sex is not None and age >= 0:
            if w is not None:
                scores["weight"] = _score_dict(score("weight", sex, age, w))
            if h is not None:
                scores["height"] = _score_dict(score("height", sex, age, h))
            if hc is not None:
                scores["head"] = _score_dict(score("head", sex, age, hc))
            if w is not None and h is not None:
                scores["wfl"] = _score_dict(score("wfl", sex, age, w, length_cm=h))
                scores["bmi"] = _score_dict(score("bmi", sex, age, bmi))
        history.append(
            {
                "measured_on": d,
                "age_days": age,
                "weight_kg": w,
                "height_cm": h,
                "head_cm": hc,
                "bmi": bmi,
                "scores": scores,
                "vitals_ids": sorted(s["vitals_ids"]),
                "head_measurement_id": s["head_id"],
            }
        )

    latest: dict = {}
    for measure, field in (
        ("weight", "weight_kg"), ("height", "height_cm"), ("head", "head_cm"),
    ):
        for row in reversed(history):
            if row[field] is not None:
                latest[measure] = _point(measure, row[field], row, measure)
                break
    for measure, field in (("wfl", "weight_kg"), ("bmi", "bmi")):
        if (measure == "wfl") != (today_age <= _WHO_MAX_DAYS):
            continue
        for row in reversed(history):
            if row["weight_kg"] is not None and row["height_cm"] is not None:
                latest[measure] = _point(measure, row[field], row, measure)
                break

    return {
        "eligible": today_age < ELIGIBLE_BELOW_DAYS,
        "sex": sex,
        "age_days": today_age,
        "latest": latest,
        "history": history,
    }


def _point(measure: str, value: float, row: dict, score_key: str) -> dict:
    return {
        "value": value,
        "unit": _UNITS[measure],
        "measured_on": row["measured_on"],
        "score": row["scores"][score_key],
    }


def _close(a: Optional[float], b: float) -> bool:
    return a is not None and abs(a - b) <= _TOL


def add_measurement(db: Session, patient: Patient, body: MeasurementIn) -> dict:
    require_eligible(patient)
    result = {"vitals_id": None, "vitals_duplicate": False, "head_measurement_id": None}

    if body.weight_kg is not None or body.height_cm is not None:
        w_lb = body.weight_kg * LB_PER_KG if body.weight_kg is not None else None
        h_in = body.height_cm / CM_PER_IN if body.height_cm is not None else None
        start = _local_to_utc_naive(datetime.combine(body.measured_on, time.min))
        end = _local_to_utc_naive(
            datetime.combine(body.measured_on + timedelta(days=1), time.min)
        )
        same_day = (
            db.query(Vitals)
            .filter(
                Vitals.patient_id == patient.id,
                Vitals.recorded_date >= start,
                Vitals.recorded_date < end,
            )
            .all()
        )
        dup = any(
            (w_lb is None or _close(v.weight, w_lb))
            and (
                h_in is None
                or (v.import_source == GROWTH_SOURCE and _close(v.height, h_in))
            )
            for v in same_day
        )
        if dup:
            result["vitals_duplicate"] = True
        else:
            created = vitals_crud.create_with_bmi(
                db,
                obj_in=VitalsCreate(
                    patient_id=patient.id,
                    recorded_date=_local_to_utc_naive(
                        datetime.combine(body.measured_on, time(12, 0))
                    ),
                    import_source=GROWTH_SOURCE,
                    weight=w_lb,
                    height=h_in,
                ),
            )
            result["vitals_id"] = created.id

    if body.head_cm is not None:
        m = GrowthMeasurement(
            patient_id=patient.id,
            measured_on=body.measured_on,
            head_circumference_cm=body.head_cm,
        )
        db.add(m)
        db.commit()
        db.refresh(m)
        result["head_measurement_id"] = m.id
    return result


def _get_measurement(db: Session, patient_id: int, mid: int) -> GrowthMeasurement:
    m = (
        db.query(GrowthMeasurement)
        .filter_by(id=mid, patient_id=patient_id)
        .first()
    )
    if m is None:
        raise NotFoundException(resource="Measurement")
    return m


def patch_measurement(
    db: Session, patient: Patient, mid: int, body: MeasurementPatch
) -> None:
    require_eligible(patient)
    m = _get_measurement(db, patient.id, mid)
    if body.head_cm is not None:
        m.head_circumference_cm = body.head_cm
    if body.measured_on is not None:
        m.measured_on = body.measured_on
    db.commit()


def delete_measurement(db: Session, patient_id: int, mid: int) -> None:
    m = _get_measurement(db, patient_id, mid)
    db.delete(m)
    db.commit()


def curves(chart: str, sex: str) -> dict:
    unit = _X_UNIT[chart]
    pcts = WHO_PERCENTILES if chart.startswith("who_") else CDC_PERCENTILES
    rng = chart_range(chart, sex)
    if rng is None:
        return {"chart": chart, "x_unit": unit, "percentiles": pcts, "points": []}
    lo, hi = int(ceil(rng[0])), int(floor(rng[1]))
    if unit == "days":
        grid = [float(x) for x in range(lo, hi + 1, 7)]
    else:  # months (CDC) and cm (wfl) both step 1
        grid = [float(x) for x in range(lo, hi + 1)]
    nd = NormalDist()
    zs = [nd.inv_cdf(p / 100) for p in pcts]
    points = []
    for x in grid:
        lms = lms_at(chart, sex, x)
        if lms is None:
            continue
        vals = []
        for z in zs:
            try:
                v = value_at_z(lms, z)
            except (ValueError, ZeroDivisionError, OverflowError):
                break
            if isinstance(v, complex) or not isfinite(v):
                break
            vals.append(v)
        if len(vals) == len(zs):
            points.append({"x": x, "values": vals})
    return {"chart": chart, "x_unit": unit, "percentiles": pcts, "points": points}
