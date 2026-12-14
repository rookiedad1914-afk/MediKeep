from datetime import date, datetime, timedelta

import pytest

from app.models.clinical import Vitals
from app.growth.models import GrowthMeasurement
from tests.utils.user import create_random_user, create_user_authentication_headers

BASE = "/api/v1/growth"


def _set_birth(db, patient, birth, gender="__keep__"):
    patient.birth_date = birth
    if gender != "__keep__":
        patient.gender = gender
    db.commit()


def _post(client, pid, **body):
    return client.post(f"{BASE}/patient/{pid}/measurements", json=body)


def _summary(client, pid):
    r = client.get(f"{BASE}/patient/{pid}")
    assert r.status_code == 200, r.text
    return r.json()


def test_adult_not_eligible(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=365 * 30))
    assert _summary(authenticated_client, test_patient.id)["eligible"] is False
    r = _post(authenticated_client, test_patient.id,
              measured_on=date.today().isoformat(), weight_kg=70)
    assert r.status_code == 400
    r = authenticated_client.put(
        f"{BASE}/patient/{test_patient.id}/sex", json={"sex": "M"})
    assert r.status_code == 400


def test_summary_without_sex_has_no_percentiles(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=400), gender=None)
    r = _post(authenticated_client, test_patient.id,
              measured_on=date.today().isoformat(), weight_kg=10)
    assert r.status_code == 200, r.text
    s = _summary(authenticated_client, test_patient.id)
    assert s["sex"] is None
    assert s["latest"]["weight"]["score"] is None
    assert all(v is None for row in s["history"] for v in row["scores"].values())


def test_set_sex_then_scores(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=400), gender=None)
    _post(authenticated_client, test_patient.id,
          measured_on=date.today().isoformat(), weight_kg=10)
    r = authenticated_client.put(
        f"{BASE}/patient/{test_patient.id}/sex", json={"sex": "M"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["sex"] == "M"
    assert s["latest"]["weight"]["score"]["percentile"] is not None
    # second PUT updates in place
    r = authenticated_client.put(
        f"{BASE}/patient/{test_patient.id}/sex", json={"sex": "F"})
    assert r.json()["sex"] == "F"
    db_session.refresh(test_patient)
    assert test_patient.gender is None


def test_post_writes_vitals_and_head(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    r = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat(),
              weight_kg=12, height_cm=85, head_cm=48)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["vitals_duplicate"] is False
    row = db_session.query(Vitals).filter_by(id=body["vitals_id"]).one()
    assert row.weight == pytest.approx(26.455, abs=0.001)
    assert row.height == pytest.approx(33.465, abs=0.001)
    assert db_session.query(GrowthMeasurement).filter_by(
        patient_id=test_patient.id).count() == 1
    assert body["head_measurement_id"] is not None


def test_post_duplicate_same_day_skips_vitals(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    kw = dict(measured_on=date.today().isoformat(), weight_kg=12, height_cm=85)
    first = _post(authenticated_client, test_patient.id, **kw).json()
    n = db_session.query(Vitals).count()
    second = _post(authenticated_client, test_patient.id, **kw).json()
    assert first["vitals_duplicate"] is False
    assert second["vitals_duplicate"] is True
    assert second["vitals_id"] is None
    assert db_session.query(Vitals).count() == n


def test_existing_vitals_not_modified(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    day = date.today().isoformat()
    r = authenticated_client.post("/api/v1/vitals/", json={
        "patient_id": test_patient.id, "recorded_date": f"{day}T08:00:00",
        "systolic_bp": 100, "diastolic_bp": 60, "weight": 25.0})
    assert r.status_code == 200, r.text
    vid = r.json()["id"]

    def snap():
        db_session.expire_all()
        v = db_session.query(Vitals).filter_by(id=vid).one()
        return {c.name: getattr(v, c.name) for c in Vitals.__table__.columns}

    before = snap()
    n = db_session.query(Vitals).count()
    g = _post(authenticated_client, test_patient.id, measured_on=day, weight_kg=13).json()
    assert g["vitals_duplicate"] is False
    assert g["vitals_id"] != vid
    assert db_session.query(Vitals).count() == n + 1
    assert snap() == before


def test_vitals_from_upstream_appear(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    day = date.today().isoformat()
    r = authenticated_client.post("/api/v1/vitals/", json={
        "patient_id": test_patient.id, "recorded_date": f"{day}T08:00:00",
        "weight": 25.0, "height": 33.0})
    vid = r.json()["id"]
    s = _summary(authenticated_client, test_patient.id)
    assert len(s["history"]) == 1
    row = s["history"][0]
    assert vid in row["vitals_ids"]
    assert row["weight_kg"] == pytest.approx(25.0 * 0.45359237)
    assert row["height_cm"] is None  # upstream heights are profile copies
    assert s["latest"]["weight"]["unit"] == "kg"
    assert "height" not in s["latest"] or s["latest"]["height"] is None


def test_upstream_profile_height_ignored(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500), gender="M")
    day = date.today().isoformat()
    # Upstream row: weight plus a stale profile height.
    authenticated_client.post("/api/v1/vitals/", json={
        "patient_id": test_patient.id, "recorded_date": f"{day}T08:00:00",
        "weight": 25.0, "height": 40.0})
    s = _summary(authenticated_client, test_patient.id)
    assert s["history"][0]["height_cm"] is None
    assert s["history"][0]["scores"]["height"] is None
    assert s["history"][0]["scores"]["wfl"] is None
    # A height-only upstream row creates no history row at all.
    authenticated_client.post("/api/v1/vitals/", json={
        "patient_id": test_patient.id, "recorded_date": "2020-01-01T08:00:00",
        "height": 30.0})
    assert len(_summary(authenticated_client, test_patient.id)["history"]) == 1
    # Growth's own height is used and tagged.
    g = _post(authenticated_client, test_patient.id, measured_on=day,
              weight_kg=12, height_cm=85).json()
    assert g["vitals_duplicate"] is False
    assert db_session.query(Vitals).filter_by(id=g["vitals_id"]).one().import_source == "growth"
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] == pytest.approx(85, abs=0.01)
    assert row["scores"]["wfl"] is not None
    # Same weight+height again is a duplicate (own height compared).
    assert _post(authenticated_client, test_patient.id, measured_on=day,
                 weight_kg=12, height_cm=85).json()["vitals_duplicate"] is True


def test_facility_timezone_day_boundary(
    authenticated_client, db_session, test_patient, monkeypatch
):
    from zoneinfo import ZoneInfo
    import app.core.utils.datetime_utils as du

    monkeypatch.setattr(du, "FACILITY_TIMEZONE", ZoneInfo("America/New_York"))
    _set_birth(db_session, test_patient, date(2025, 6, 1), gender="F")
    # 23:30Z on 03-10 is 19:30 EDT on 03-10 (DST began 03-08).
    r = authenticated_client.post("/api/v1/vitals/", json={
        "patient_id": test_patient.id, "recorded_date": "2026-03-10T23:30:00Z",
        "weight": 20.0})
    assert r.status_code == 200, r.text
    # 01:00Z on 03-11 is 21:00 EDT on 03-10 too.
    s = _summary(authenticated_client, test_patient.id)
    assert [h["measured_on"] for h in s["history"]] == ["2026-03-10"]
    assert s["history"][0]["age_days"] == (date(2026, 3, 10) - date(2025, 6, 1)).days
    dup = _post(authenticated_client, test_patient.id, measured_on="2026-03-10",
                weight_kg=20.0 * 0.45359237).json()
    assert dup["vitals_duplicate"] is True
    # New insert is stored at local noon (16:00Z) of the measured day.
    new = _post(authenticated_client, test_patient.id, measured_on="2026-03-10",
                weight_kg=9).json()
    row = db_session.query(Vitals).filter_by(id=new["vitals_id"]).one()
    assert row.recorded_date == datetime(2026, 3, 10, 16, 0)


def test_history_uses_age_at_measurement(authenticated_client, db_session, test_patient):
    today = date.today()
    _set_birth(db_session, test_patient, today - timedelta(days=800), gender="F")
    birth = today - timedelta(days=800)
    for age in (700, 790):
        r = _post(authenticated_client, test_patient.id,
                  measured_on=(birth + timedelta(days=age)).isoformat(), weight_kg=12)
        assert r.status_code == 200, r.text
    hist = {h["age_days"]: h for h in _summary(authenticated_client, test_patient.id)["history"]}
    young, old = hist[700]["scores"]["weight"], hist[790]["scores"]["weight"]
    assert young["chart"] == "who_wfa" and young["percentile"] is not None
    assert old["chart"] == "cdc_wtage" and old["percentile"] is not None


def test_head_edit_delete(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    mid = _post(authenticated_client, test_patient.id,
                measured_on=date.today().isoformat(), head_cm=42).json()["head_measurement_id"]
    r = authenticated_client.patch(
        f"{BASE}/patient/{test_patient.id}/measurements/{mid}", json={"head_cm": 43.5})
    assert r.status_code == 200, r.text
    assert db_session.query(GrowthMeasurement).filter_by(id=mid).one().head_circumference_cm == 43.5
    r = authenticated_client.delete(f"{BASE}/patient/{test_patient.id}/measurements/{mid}")
    assert r.status_code in (200, 204)
    db_session.expire_all()
    assert db_session.query(GrowthMeasurement).filter_by(id=mid).count() == 0
    r = authenticated_client.delete(f"{BASE}/patient/{test_patient.id}/measurements/{mid}")
    assert r.status_code == 404


def test_other_user_forbidden(client, authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    other = create_random_user(db_session)
    headers = create_user_authentication_headers(
        client=client, username=other["username"], password=other["password"])
    pid = test_patient.id
    for r in (
        client.get(f"{BASE}/patient/{pid}", headers=headers),
        client.post(f"{BASE}/patient/{pid}/measurements", headers=headers,
                    json={"measured_on": date.today().isoformat(), "weight_kg": 5}),
        client.put(f"{BASE}/patient/{pid}/sex", headers=headers, json={"sex": "M"}),
        client.patch(f"{BASE}/patient/{pid}/measurements/1", headers=headers,
                     json={"head_cm": 40}),
        client.delete(f"{BASE}/patient/{pid}/measurements/1", headers=headers),
    ):
        assert r.status_code in (403, 404)


def test_post_requires_a_measurement(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    r = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat())
    assert r.status_code == 422


def test_curves_shape(authenticated_client):
    r = authenticated_client.get(f"{BASE}/curves/who_wfa?sex=F")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["percentiles"] == [3, 15, 50, 85, 97]
    assert d["x_unit"] == "days"
    p0 = d["points"][0]
    assert p0["x"] == 0
    assert p0["values"] == sorted(p0["values"]) and len(p0["values"]) == 5
    assert d["points"][1]["x"] == 7
    r = authenticated_client.get(f"{BASE}/curves/cdc_wtage?sex=M")
    assert len(r.json()["percentiles"]) == 9 and r.json()["x_unit"] == "months"
    r = authenticated_client.get(f"{BASE}/curves/who_wfl?sex=M")
    assert r.json()["x_unit"] == "cm"
    assert authenticated_client.get(f"{BASE}/curves/bogus?sex=M").status_code == 422


def test_cannot_touch_other_patients_measurement(
    authenticated_client, db_session, test_user, test_patient
):
    from app.crud.patient import patient as patient_crud
    from app.schemas.patient import PatientCreate

    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    other = create_random_user(db_session)
    p2 = patient_crud.create_for_user(
        db_session, user_id=other["user"].id,
        patient_data=PatientCreate(first_name="Two", last_name="Kid",
                                   birth_date=date.today() - timedelta(days=100),
                                   gender="F", address="123 Other Street"))
    row = GrowthMeasurement(patient_id=p2.id, measured_on=date.today(),
                            head_circumference_cm=40)
    db_session.add(row)
    db_session.commit()
    foreign = row.id
    url = f"{BASE}/patient/{test_patient.id}/measurements/{foreign}"
    assert authenticated_client.patch(url, json={"head_cm": 99}).status_code == 404
    assert authenticated_client.delete(url).status_code == 404
    db_session.expire_all()
    assert db_session.query(GrowthMeasurement).filter_by(id=foreign).one().head_circumference_cm == 40


def test_latest_wfl_and_bmi_by_age(authenticated_client, db_session, test_patient):
    today = date.today().isoformat()
    _set_birth(db_session, test_patient, date.today() - timedelta(days=400), gender="M")
    _post(authenticated_client, test_patient.id, measured_on=today, weight_kg=10, height_cm=75)
    lat = _summary(authenticated_client, test_patient.id)["latest"]
    assert lat["wfl"]["score"] is not None and lat.get("bmi") is None
    _set_birth(db_session, test_patient, date.today() - timedelta(days=1500))
    lat = _summary(authenticated_client, test_patient.id)["latest"]
    assert lat.get("wfl") is None
