"""One-time import of growth readings from a baby-tracker CSV export.

Reads only the growth rows (weight, height, head size) of an export with the
columns ``Type``, ``Profile Name``, ``Start Date/time``, ``Start Date/time (Epoch)``,
``Time Zone``, ``[Growth] ...`` and ``[Profile] Birth Date`` / ``[Profile] Sex``;
everything else in the file is ignored. Each reading goes through the same
``add_measurement`` path as the Growth tab, so the usual rules hold: weight and
height land in Vitals, one head and one height per day, dates between birth and
today, and re-running the same file adds nothing.

Run inside the app container (dry run first, then --apply):

    docker exec medikeep-app python -m app.growth.import_tracker \
        --file /tmp/export.csv --patient-id 3 --profile "Sam"
    docker exec medikeep-app python -m app.growth.import_tracker \
        --file /tmp/export.csv --patient-id 3 --profile "Sam" --apply
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.deps import BusinessLogicException, ConflictException, ValidationException
from app.growth import service
from app.growth.models import GrowthHeight, GrowthMeasurement, GrowthProfile
from app.growth.schemas import MeasurementIn
from app.growth.sex import resolve_sex
from app.models.patient import Patient

KG_PER_LB = 0.45359237
CM_PER_IN = 2.54

_WEIGHT_UNITS = {
    "kg": 1.0, "kgs": 1.0, "kilogram": 1.0, "kilograms": 1.0,
    "g": 0.001, "gram": 0.001, "grams": 0.001,
    "lb": KG_PER_LB, "lbs": KG_PER_LB, "pound": KG_PER_LB, "pounds": KG_PER_LB,
    "oz": KG_PER_LB / 16,
}
_LENGTH_UNITS = {
    "cm": 1.0, "centimeter": 1.0, "centimeters": 1.0, "mm": 0.1,
    "in": CM_PER_IN, "inch": CM_PER_IN, "inches": CM_PER_IN, '"': CM_PER_IN,
    "m": 100.0,
}
_DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
    "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p",
    "%m/%d/%y %H:%M", "%m/%d/%y %I:%M %p",
)
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y")
_LB_OZ = re.compile(r"^\s*([\d.,]+)\s*lbs?\s*([\d.,]+)\s*oz\s*$", re.I)


@dataclass
class Reading:
    profile: str
    measured_on: date
    order: float
    weight_kg: Optional[float] = None
    height_cm: Optional[float] = None
    head_cm: Optional[float] = None
    birth_date: Optional[date] = None
    sex: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class Day:
    measured_on: date
    weight_kg: Optional[float] = None
    height_cm: Optional[float] = None
    head_cm: Optional[float] = None


@dataclass
class Report:
    would_add: int = 0
    added: int = 0
    conflicts: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    sex_set: Optional[str] = None


# --- parsing -----------------------------------------------------------------


def _num(text: str) -> Optional[float]:
    text = (text or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _convert(raw: str, unit: str, table: dict, what: str, warnings: list) -> Optional[float]:
    raw = (raw or "").strip()
    if not raw:
        return None
    if table is _WEIGHT_UNITS:
        m = _LB_OZ.match(raw)
        if m:
            lb, oz = _num(m.group(1)), _num(m.group(2))
            if lb is not None and oz is not None:
                return (lb + oz / 16) * KG_PER_LB
    value = _num(raw)
    factor = table.get((unit or "").strip().lower())
    if value is None or factor is None:
        warnings.append(f"{what} '{raw}' with unit '{unit}' not understood; skipped")
        return None
    return value * factor


def _parse_datetime(text: str) -> Optional[datetime]:
    text = (text or "").strip()
    if not text:
        return None
    for fmt in _DATETIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        dt = datetime.fromisoformat(text)
        return dt.replace(tzinfo=None) if dt.tzinfo else dt
    except ValueError:
        return None


def _parse_date(text: str) -> Optional[date]:
    text = (text or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    dt = _parse_datetime(text)
    return dt.date() if dt else None


def _epoch(text: str) -> Optional[float]:
    v = _num(text)
    if v is None:
        return None
    return v / 1000 if v > 1e11 else v  # milliseconds vs seconds


def _local_day(row: dict) -> tuple[Optional[date], float]:
    """The reading's calendar day as the caregiver saw it, plus a sort key."""
    wall = _parse_datetime(row.get("Start Date/time", ""))
    epoch = _epoch(row.get("Start Date/time (Epoch)", ""))
    if wall is not None:
        return wall.date(), epoch if epoch is not None else wall.timestamp()
    if epoch is not None:
        try:
            tz = ZoneInfo((row.get("Time Zone") or "").strip())
        except Exception:
            tz = timezone.utc
        return datetime.fromtimestamp(epoch, tz).date(), epoch
    return None, 0.0


def _is_growth(row: dict) -> bool:
    if (row.get("Type") or "").strip().lower() == "growth":
        return True
    return any((row.get(f"[Growth] {k}") or "").strip() for k in ("Weight", "Height", "Head Size"))


def read_rows(rows: Iterable[dict]) -> list[Reading]:
    out = []
    for row in rows:
        if not _is_growth(row):
            continue
        day, order = _local_day(row)
        if day is None:
            continue
        warnings: list[str] = []
        r = Reading(
            profile=(row.get("Profile Name") or "").strip(),
            measured_on=day,
            order=order,
            weight_kg=_convert(row.get("[Growth] Weight", ""), row.get("[Growth] Weight Unit", ""),
                               _WEIGHT_UNITS, "weight", warnings),
            height_cm=_convert(row.get("[Growth] Height", ""), row.get("[Growth] Height Unit", ""),
                               _LENGTH_UNITS, "height", warnings),
            head_cm=_convert(row.get("[Growth] Head Size", ""),
                             row.get("[Growth] Head Size Unit", ""),
                             _LENGTH_UNITS, "head size", warnings),
            birth_date=_parse_date(row.get("[Profile] Birth Date", "")),
            sex=resolve_sex(row.get("[Profile] Sex"), None),
            warnings=warnings,
        )
        if r.weight_kg is None and r.height_cm is None and r.head_cm is None and not warnings:
            continue
        out.append(r)
    return out


def read_export(path) -> list[Reading]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return read_rows(csv.DictReader(f))


def profiles(readings: Iterable[Reading]) -> dict[str, tuple[Optional[date], Optional[str]]]:
    out: dict[str, tuple[Optional[date], Optional[str]]] = {}
    for r in readings:
        prev = out.get(r.profile, (None, None))
        out[r.profile] = (prev[0] or r.birth_date, prev[1] or r.sex)
    return out


def collapse(readings: Iterable[Reading]) -> tuple[list[Day], list[str]]:
    """One Day per date; for each measure the latest reading of that day wins."""
    by_day: dict[date, list[Reading]] = {}
    for r in readings:
        by_day.setdefault(r.measured_on, []).append(r)
    days, notes = [], []
    for d in sorted(by_day):
        rs = sorted(by_day[d], key=lambda r: r.order)
        day = Day(measured_on=d)
        for attr in ("weight_kg", "height_cm", "head_cm"):
            values = [getattr(r, attr) for r in rs if getattr(r, attr) is not None]
            if values:
                setattr(day, attr, values[-1])
            if len({round(v, 2) for v in values}) > 1:
                notes.append(
                    f"{d.isoformat()}: {len(values)} different {attr.split('_')[0]} readings; "
                    f"kept the latest ({values[-1]:.2f})"
                )
        days.append(day)
    return days, notes


# --- applying ----------------------------------------------------------------


def _dry_check(db: Session, patient: Patient, day: Day) -> None:
    """Raise the same errors add_measurement would, without writing."""
    service.require_eligible(patient)
    service._check_date(patient, day.measured_on)
    if day.head_cm is not None:
        service._existing_or_conflict(
            service._same_day(db, GrowthMeasurement, patient.id, day.measured_on),
            day.head_cm, lambda r: r.head_circumference_cm, "head circumference",
            day.measured_on,
        )
    if day.height_cm is not None:
        service._existing_or_conflict(
            service._same_day(db, GrowthHeight, patient.id, day.measured_on),
            day.height_cm, lambda r: r.height_cm, "height", day.measured_on,
        )


def apply_days(db: Session, patient: Patient, days: list[Day], sex: Optional[str],
               apply: bool, user_id: Optional[int] = None) -> Report:
    rep = Report()
    has_profile = db.query(GrowthProfile).filter_by(patient_id=patient.id).first() is not None
    if sex and not has_profile and resolve_sex(patient.gender, None) is None:
        rep.sex_set = sex
        if apply:
            service.set_sex(db, patient, sex)
    for day in days:
        label = day.measured_on.isoformat()
        try:
            body = MeasurementIn(measured_on=day.measured_on, weight_kg=day.weight_kg,
                                 height_cm=day.height_cm, head_cm=day.head_cm)
            if apply:
                service.add_measurement(db, patient, body, user_id=user_id)
                rep.added += 1
            else:
                _dry_check(db, patient, day)
                rep.would_add += 1
        except ConflictException:
            db.rollback()
            rep.conflicts.append(f"{label}: a different head or height is already recorded")
        except (ValidationException, BusinessLogicException, ValidationError, ValueError) as e:
            db.rollback()
            msg = getattr(e, "message", None) or str(e).splitlines()[0]
            rep.errors.append(f"{label}: {msg}")
    return rep


# --- command line ------------------------------------------------------------


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", required=True, help="CSV export from the baby-tracker app")
    ap.add_argument("--patient-id", type=int, required=True, help="MediKeep patient id")
    ap.add_argument("--profile", help="Profile Name in the export (needed if it has several)")
    ap.add_argument("--apply", action="store_true", help="write; without it, only a dry run")
    ap.add_argument("--force", action="store_true",
                    help="import even if the export's birth date differs from the patient's")
    args = ap.parse_args(argv)

    readings = read_export(args.file)
    profs = profiles(readings)
    if not profs:
        print("No growth rows found in the file.")
        return 1
    name = args.profile
    if name is None:
        if len(profs) > 1:
            print("The file has several profiles; pick one with --profile:")
            for p, (b, s) in profs.items():
                print(f"  {p!r}  born {b or '?'}  sex {s or '?'}")
            return 2
        name = next(iter(profs))
    if name not in profs:
        print(f"Profile {name!r} not in file. Profiles: {', '.join(map(repr, profs))}")
        return 2
    mine = [r for r in readings if r.profile == name]
    birth, sex = profs[name]

    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        patient = db.query(Patient).filter_by(id=args.patient_id).first()
        if patient is None:
            print(f"No patient with id {args.patient_id}.")
            return 2
        if birth and patient.birth_date and birth != patient.birth_date and not args.force:
            print(f"Birth date mismatch: export says {birth}, patient {args.patient_id} has "
                  f"{patient.birth_date}. Check --patient-id, or pass --force.")
            return 2
        days, notes = collapse(mine)
        rep = apply_days(db, patient, days, sex, apply=args.apply)
    finally:
        db.close()

    mode = "IMPORTED" if args.apply else "DRY RUN (nothing written; add --apply to import)"
    print(f"{mode}: profile {name!r} -> patient {args.patient_id}")
    span = f" ({days[0].measured_on} to {days[-1].measured_on})" if days else ""
    print(f"  growth rows read: {len(mine)}; days: {len(days)}{span}")
    print(f"  {'added' if args.apply else 'would add'}: {rep.added if args.apply else rep.would_add}")
    if rep.sex_set:
        print(f"  chart sex {'set' if args.apply else 'would be set'} to {rep.sex_set}")
    for title, items in (("unit warnings", [w for r in mine for w in r.warnings]),
                         ("same-day duplicates", notes), ("conflicts (skipped)", rep.conflicts),
                         ("errors (skipped)", rep.errors)):
        if items:
            print(f"  {title}: {len(items)}")
            for line in items:
                print(f"    - {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
