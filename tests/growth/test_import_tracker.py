"""One-time import of growth rows from a baby-tracker CSV export."""

import csv
from datetime import date, datetime, timedelta

import pytest

from app.growth import import_tracker as it
from app.growth.models import GrowthHeight, GrowthMeasurement, GrowthProfile
from app.models.clinical import Vitals

HEADER = [
    "Type", "Profile Name", "Start Date/time", "Start Date/time (Epoch)",
    "Created By Caregiver", "Last Updated By Caregiver", "Note", "Photo", "Time Zone",
    "[Growth] Head Size", "[Growth] Head Size Unit", "[Growth] Height",
    "[Growth] Height Unit", "[Growth] Weight", "[Growth] Weight Unit",
    "[Sleep] Duration (Seconds)", "[Profile] Birth Date", "[Profile] Sex",
]


def _epoch(local: str, tz: str) -> int:
    from zoneinfo import ZoneInfo

    dt = datetime.strptime(local, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz))
    return int(dt.timestamp())


def _row(type_="Growth", profile="Sam", local="2025-03-02 09:00", tz="America/New_York",
         head="", head_u="", height="", height_u="", weight="", weight_u="",
         birth="2025-01-10", sex="Male"):
    return {
        "Type": type_, "Profile Name": profile, "Start Date/time": local,
        "Start Date/time (Epoch)": str(_epoch(local, tz)), "Time Zone": tz,
        "[Growth] Head Size": head, "[Growth] Head Size Unit": head_u,
        "[Growth] Height": height, "[Growth] Height Unit": height_u,
        "[Growth] Weight": weight, "[Growth] Weight Unit": weight_u,
        "[Profile] Birth Date": birth, "[Profile] Sex": sex,
    }


def _write(tmp_path, rows):
    p = tmp_path / "export.csv"
    with open(p, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return p


def test_reads_only_growth_rows_and_converts_units(tmp_path):
    p = _write(tmp_path, [
        _row(type_="Sleep"),
        _row(weight="11.5", weight_u="lb", height="22", height_u="in", head="15", head_u="in"),
        _row(local="2025-04-02 09:00", weight="5200", weight_u="g", height="58", height_u="cm",
             head="39", head_u="cm"),
    ])
    readings = it.read_export(p)
    assert len(readings) == 2
    a, b = readings
    assert a.measured_on == date(2025, 3, 2)
    assert a.weight_kg == pytest.approx(11.5 * 0.45359237)
    assert a.height_cm == pytest.approx(22 * 2.54)
    assert a.head_cm == pytest.approx(15 * 2.54)
    assert b.weight_kg == pytest.approx(5.2)
    assert (b.height_cm, b.head_cm) == (58.0, 39.0)


def test_lb_oz_weight_unit(tmp_path):
    p = _write(tmp_path, [_row(weight="11 lb 8 oz", weight_u="lb")])
    (r,) = it.read_export(p)
    assert r.weight_kg == pytest.approx(11.5 * 0.45359237)


def test_local_date_comes_from_row_time_zone(tmp_path):
    # 23:30 in Los Angeles is already the next day in UTC; the reading belongs to 03-02.
    p = _write(tmp_path, [_row(local="2025-03-02 23:30", tz="America/Los_Angeles",
                               weight="5", weight_u="kg")])
    (r,) = it.read_export(p)
    assert r.measured_on == date(2025, 3, 2)


def test_unknown_unit_is_reported_not_guessed(tmp_path):
    p = _write(tmp_path, [_row(weight="5", weight_u="stone", height="50", height_u="cm")])
    (r,) = it.read_export(p)
    assert r.weight_kg is None
    assert r.height_cm == 50.0
    assert any("stone" in w for w in r.warnings)


def test_profiles_listed_with_birth_and_sex(tmp_path):
    p = _write(tmp_path, [
        _row(profile="Sam", weight="5", weight_u="kg"),
        _row(profile="Ava", birth="2023-06-01", sex="Female", weight="12", weight_u="kg"),
    ])
    profs = it.profiles(it.read_export(p))
    assert profs["Sam"] == (date(2025, 1, 10), "M")
    assert profs["Ava"] == (date(2023, 6, 1), "F")


def test_collapse_keeps_latest_per_measure_and_merges_day(tmp_path):
    p = _write(tmp_path, [
        _row(local="2025-03-02 08:00", weight="5.0", weight_u="kg"),
        _row(local="2025-03-02 18:00", weight="5.1", weight_u="kg"),
        _row(local="2025-03-02 12:00", height="55", height_u="cm"),
    ])
    days, notes = it.collapse(it.read_export(p))
    assert len(days) == 1
    d = days[0]
    assert (d.weight_kg, d.height_cm, d.head_cm) == (5.1, 55.0, None)
    assert len(notes) == 1 and "2025-03-02" in notes[0]


# --- applying to the database ------------------------------------------------


def _young(db, patient, birth):
    patient.birth_date = birth
    patient.gender = None
    db.commit()
    db.refresh(patient)
    return patient


def _days(*specs):
    return [it.Day(measured_on=d, weight_kg=w, height_cm=h, head_cm=c) for d, w, h, c in specs]


def test_dry_run_writes_nothing(db_session, test_patient):
    birth = date.today() - timedelta(days=200)
    _young(db_session, test_patient, birth)
    days = _days((birth + timedelta(days=30), 4.5, 55.0, 38.0))
    rep = it.apply_days(db_session, test_patient, days, sex="M", apply=False)
    assert rep.would_add == 1 and rep.added == 0
    assert db_session.query(Vitals).filter_by(patient_id=test_patient.id).count() == 0
    assert db_session.query(GrowthProfile).filter_by(patient_id=test_patient.id).count() == 0


def test_apply_writes_and_rerun_is_harmless(db_session, test_patient):
    birth = date.today() - timedelta(days=200)
    _young(db_session, test_patient, birth)
    days = _days(
        (birth + timedelta(days=30), 4.5, 55.0, 38.0),
        (birth + timedelta(days=60), 5.6, None, 39.5),
    )
    rep = it.apply_days(db_session, test_patient, days, sex="M", apply=True)
    assert rep.added == 2 and rep.conflicts == [] and rep.errors == []
    assert db_session.query(GrowthHeight).filter_by(patient_id=test_patient.id).count() == 1
    assert db_session.query(GrowthMeasurement).filter_by(patient_id=test_patient.id).count() == 2
    assert db_session.query(GrowthProfile).filter_by(patient_id=test_patient.id).one().sex == "M"
    vitals_before = db_session.query(Vitals).filter_by(patient_id=test_patient.id).count()

    again = it.apply_days(db_session, test_patient, days, sex="M", apply=True)
    assert again.conflicts == [] and again.errors == []
    assert db_session.query(Vitals).filter_by(patient_id=test_patient.id).count() == vitals_before
    assert db_session.query(GrowthHeight).filter_by(patient_id=test_patient.id).count() == 1
    assert db_session.query(GrowthMeasurement).filter_by(patient_id=test_patient.id).count() == 2


def test_existing_sex_is_not_overwritten(db_session, test_patient):
    birth = date.today() - timedelta(days=200)
    _young(db_session, test_patient, birth)
    db_session.add(GrowthProfile(patient_id=test_patient.id, sex="F"))
    db_session.commit()
    it.apply_days(db_session, test_patient, _days((birth + timedelta(days=5), 3.5, None, None)),
                  sex="M", apply=True)
    assert db_session.query(GrowthProfile).filter_by(patient_id=test_patient.id).one().sex == "F"


def test_conflicts_and_bad_dates_are_reported_and_skipped(db_session, test_patient):
    birth = date.today() - timedelta(days=200)
    _young(db_session, test_patient, birth)
    day = birth + timedelta(days=30)
    it.apply_days(db_session, test_patient, _days((day, None, 55.0, None)), sex="M", apply=True)
    rep = it.apply_days(
        db_session, test_patient,
        _days((day, None, 56.0, None), (birth - timedelta(days=1), 3.0, None, None),
              (birth + timedelta(days=40), 4.9, None, None)),
        sex="M", apply=True,
    )
    assert len(rep.conflicts) == 1 and day.isoformat() in rep.conflicts[0]
    assert len(rep.errors) == 1
    assert rep.added == 1


# --- command line ------------------------------------------------------------


@pytest.fixture
def cli_db(db_session, monkeypatch):
    import app.core.database as dbmod

    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(dbmod, "SessionLocal", lambda: db_session)
    return db_session


def test_cli_dry_run_then_apply(tmp_path, cli_db, test_patient, capsys):
    birth = date.today() - timedelta(days=200)
    _young(cli_db, test_patient, birth)
    d1 = (birth + timedelta(days=30)).strftime("%Y-%m-%d 09:00")
    p = _write(tmp_path, [
        _row(profile="Sam", local=d1, birth=birth.isoformat(), weight="4.5", weight_u="kg",
             head="38", head_u="cm"),
        _row(profile="Ava", birth="2023-06-01", sex="Female", weight="12", weight_u="kg"),
    ])
    args = ["--file", str(p), "--patient-id", str(test_patient.id)]

    assert it.main(args) == 2
    assert "several profiles" in capsys.readouterr().out

    assert it.main(args + ["--profile", "Sam"]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "would add: 1" in out
    assert cli_db.query(GrowthMeasurement).filter_by(patient_id=test_patient.id).count() == 0

    assert it.main(args + ["--profile", "Sam", "--apply"]) == 0
    assert "added: 1" in capsys.readouterr().out
    assert cli_db.query(GrowthMeasurement).filter_by(patient_id=test_patient.id).count() == 1


def test_cli_refuses_birth_date_mismatch(tmp_path, cli_db, test_patient, capsys):
    birth = date.today() - timedelta(days=200)
    _young(cli_db, test_patient, birth)
    p = _write(tmp_path, [_row(birth=(birth - timedelta(days=3)).isoformat(),
                               local=(birth + timedelta(days=5)).strftime("%Y-%m-%d 09:00"),
                               weight="4", weight_u="kg")])
    rc = it.main(["--file", str(p), "--patient-id", str(test_patient.id), "--apply"])
    assert rc == 2 and "Birth date mismatch" in capsys.readouterr().out
    assert cli_db.query(Vitals).filter_by(patient_id=test_patient.id).count() == 0
