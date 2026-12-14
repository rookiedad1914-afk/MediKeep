"""Growth business logic: history assembly, scoring, writes, curves."""

from datetime import date, datetime, time, timedelta, timezone
from math import ceil, floor, isfinite
from statistics import NormalDist
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.api.activity_logging import log_create
from app.api.deps import (
    BusinessLogicException,
    ConflictException,
    NotFoundException,
    ValidationException,
)
from app.core.utils.datetime_utils import get_facility_timezone, get_facility_today
from app.crud.vitals import vitals as vitals_crud
from app.growth.engine import score, value_at_z
from app.growth.models import GrowthHeight, GrowthMeasurement, GrowthProfile
from app.growth.schemas import HeightPatch, MeasurementIn, MeasurementPatch
from app.growth.sex import resolve_sex
from app.growth.tables import chart_range, lms_at
from app.models.activity_log import EntityType
from app.models.clinical import Vitals
from app.models.patient import Patient
from app.schemas.vitals import VitalsCreate

LB_PER_KG = 1 / 0.45359237
KG_PER_LB = 0.45359237
CM_PER_IN = 2.54
ELIGIBLE_BELOW_DAYS = 7305
_TOL = 0.01
# import_source tag on vitals rows this module inserts. Informational only: growth
# never reads vitals.height (Ruling R9) -- heights come from growth_height.
GROWTH_SOURCE = "growth"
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

    # date -> measure -> (sort key, value); ids alongside
    days: dict[date, dict] = {}

    def slot(d: date) -> dict:
        return days.setdefault(
            d,
            {
                "w": None, "h": None, "hc": None,
                "vitals_ids": [], "head_id": None, "height_id": None,
            },
        )

    # Weight comes from every vitals row. Heights never do (Ruling R9):
    # upstream's Vitals form rewrites a row's height with the profile height,
    # so only growth_height is trusted.
    rows = (
        db.query(Vitals)
        .filter(Vitals.patient_id == patient.id, Vitals.weight.isnot(None))
        .all()
    )
    for v in rows:
        s = slot(_local_date(v.recorded_date))
        key = (v.recorded_date, v.id)
        if s["w"] is None or key > s["w"][0]:
            s["w"] = (key, v.weight * KG_PER_LB)
        s["vitals_ids"].append(v.id)
    # Same-day rule for growth-owned readings: latest created_at (then id) wins.
    for gh in db.query(GrowthHeight).filter_by(patient_id=patient.id).all():
        s = slot(gh.measured_on)
        key = (_naive(gh.created_at), gh.id)
        if s["h"] is None or key > s["h"][0]:
            s["h"] = (key, gh.height_cm)
            s["height_id"] = gh.id
    for m in db.query(GrowthMeasurement).filter_by(patient_id=patient.id).all():
        s = slot(m.measured_on)
        key = (_naive(m.created_at), m.id)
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
                "height_measurement_id": s["height_id"],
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


def _naive(dt: Optional[datetime]) -> datetime:
    """Comparable created_at: SQLite drops tzinfo, Postgres keeps it."""
    if dt is None:
        return datetime.min
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _close(a: Optional[float], b: float) -> bool:
    return a is not None and abs(a - b) <= _TOL


def _check_date(patient: Patient, on: date) -> None:
    """measured_on must fall between birth and facility today (inclusive)."""
    if patient.birth_date is not None and on < patient.birth_date:
        raise ValidationException(
            message="Measurement date cannot be before the date of birth"
        )
    if on > get_facility_today():
        raise ValidationException(message="Measurement date cannot be in the future")


def _same_day(db: Session, model, patient_id: int, on: date, exclude_id=None):
    q = db.query(model).filter(model.patient_id == patient_id, model.measured_on == on)
    if exclude_id is not None:
        q = q.filter(model.id != exclude_id)
    return q.order_by(model.id).all()


_CONFLICT = (
    "A {what} measurement is already recorded for {on}. "
    "Edit or delete the existing one in the Growth history instead."
)


def _existing_or_conflict(rows, value: float, value_of, what: str, on: date):
    """None if the day is free; the row if it holds the same value; else 409."""
    if not rows:
        return None
    for r in rows:
        if _close(value_of(r), value):
            return r
    raise ConflictException(message=_CONFLICT.format(what=what, on=on.isoformat()))


def add_measurement(
    db: Session,
    patient: Patient,
    body: MeasurementIn,
    user_id: Optional[int] = None,
    request: Optional[Request] = None,
) -> dict:
    require_eligible(patient)
    _check_date(patient, body.measured_on)
    result = {
        "vitals_id": None,
        "vitals_duplicate": False,
        "head_measurement_id": None,
        "height_measurement_id": None,
    }

    # One head and one height per day: resolve conflicts before writing anything.
    same_head = same_height = None
    if body.head_cm is not None:
        same_head = _existing_or_conflict(
            _same_day(db, GrowthMeasurement, patient.id, body.measured_on),
            body.head_cm, lambda r: r.head_circumference_cm, "head circumference",
            body.measured_on,
        )
    if body.height_cm is not None:
        same_height = _existing_or_conflict(
            _same_day(db, GrowthHeight, patient.id, body.measured_on),
            body.height_cm, lambda r: r.height_cm, "height", body.measured_on,
        )

    new_height = body.height_cm is not None and same_height is None
    if body.weight_kg is not None or body.height_cm is not None:
        w_lb = body.weight_kg * LB_PER_KG if body.weight_kg is not None else None
        weight_dup = False
        if w_lb is not None:
            start = _local_to_utc_naive(datetime.combine(body.measured_on, time.min))
            end = _local_to_utc_naive(
                datetime.combine(body.measured_on + timedelta(days=1), time.min)
            )
            weight_dup = any(
                _close(v.weight, w_lb)
                for v in db.query(Vitals).filter(
                    Vitals.patient_id == patient.id,
                    Vitals.recorded_date >= start,
                    Vitals.recorded_date < end,
                )
            )
        write_w = w_lb if (w_lb is not None and not weight_dup) else None
        write_h = body.height_cm / CM_PER_IN if new_height else None
        if write_w is None and write_h is None:
            result["vitals_duplicate"] = True
        else:
            # Same CRUD call upstream's create endpoint uses, then the same
            # activity log entry handle_create_with_logging writes.
            created = vitals_crud.create_with_bmi(
                db,
                obj_in=VitalsCreate(
                    patient_id=patient.id,
                    recorded_date=_local_to_utc_naive(
                        datetime.combine(body.measured_on, time(12, 0))
                    ),
                    import_source=GROWTH_SOURCE,
                    weight=write_w,
                    height=write_h,
                ),
            )
            result["vitals_id"] = created.id
            if user_id is not None:
                log_create(
                    db=db,
                    entity_type=EntityType.VITALS,
                    entity_obj=created,
                    user_id=user_id,
                    request=request,
                )

    if new_height:
        gh = GrowthHeight(
            patient_id=patient.id,
            measured_on=body.measured_on,
            height_cm=body.height_cm,
            vitals_id=result["vitals_id"],
        )
        db.add(gh)
        db.commit()
        db.refresh(gh)
        result["height_measurement_id"] = gh.id
    elif same_height is not None:
        result["height_measurement_id"] = same_height.id

    if same_head is not None:
        result["head_measurement_id"] = same_head.id
    elif body.head_cm is not None:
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


def _get_owned(db: Session, model, patient_id: int, mid: int):
    # IDOR guard: the row must belong to the patient the caller was authorised for.
    row = db.query(model).filter_by(id=mid, patient_id=patient_id).first()
    if row is None:
        raise NotFoundException(resource="Measurement")
    return row


def _move_date(db: Session, patient: Patient, row, model, on: date, what: str) -> None:
    _check_date(patient, on)
    if on != row.measured_on and _same_day(db, model, patient.id, on, exclude_id=row.id):
        raise ConflictException(message=_CONFLICT.format(what=what, on=on.isoformat()))
    row.measured_on = on


def patch_measurement(
    db: Session, patient: Patient, mid: int, body: MeasurementPatch
) -> None:
    require_eligible(patient)
    m = _get_owned(db, GrowthMeasurement, patient.id, mid)
    if body.measured_on is not None:
        _move_date(db, patient, m, GrowthMeasurement, body.measured_on,
                   "head circumference")
    if body.head_cm is not None:
        m.head_circumference_cm = body.head_cm
    db.commit()


def delete_measurement(db: Session, patient_id: int, mid: int) -> None:
    m = _get_owned(db, GrowthMeasurement, patient_id, mid)
    db.delete(m)
    db.commit()


def patch_height(db: Session, patient: Patient, hid: int, body: HeightPatch) -> None:
    """Correct a growth height. The linked vitals row is upstream data and is
    left as is; growth never reads vitals.height (Ruling R9)."""
    require_eligible(patient)
    h = _get_owned(db, GrowthHeight, patient.id, hid)
    if body.measured_on is not None:
        _move_date(db, patient, h, GrowthHeight, body.measured_on, "height")
    if body.height_cm is not None:
        h.height_cm = body.height_cm
    db.commit()


def delete_height(db: Session, patient_id: int, hid: int) -> None:
    """Remove a growth height. The linked vitals row stays (upstream data)."""
    h = _get_owned(db, GrowthHeight, patient_id, hid)
    db.delete(h)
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
