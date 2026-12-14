from datetime import date, datetime, timedelta

import pytest

from app.models.clinical import Vitals
from app.growth.models import GrowthHeight, GrowthMeasurement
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
    gh = db_session.query(GrowthHeight).filter_by(patient_id=test_patient.id).one()
    assert gh.id == body["height_measurement_id"]
    assert gh.height_cm == pytest.approx(85)
    assert gh.vitals_id == body["vitals_id"]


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
    # The reading groups under facility-local 03-10 (UTC date is also 03-10,
    # but a naive UTC-date grouping would misplace readings after 00:00Z).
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
    assert lat["bmi"] is not None
    assert lat["bmi"]["value"] == pytest.approx(10 / 0.75 ** 2, abs=0.01)
    assert lat["bmi"]["score"]["chart"] == "cdc_bmiage"


# --- Ruling R9: growth-owned heights -------------------------------------------------


def _heights_url(pid, hid):
    return f"{BASE}/patient/{pid}/heights/{hid}"


def test_upstream_vitals_edit_does_not_change_growth_height(
    authenticated_client, db_session, test_patient
):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500), gender="M")
    day = date.today().isoformat()
    g = _post(authenticated_client, test_patient.id, measured_on=day,
              weight_kg=12, height_cm=85).json()
    vid = g["vitals_id"]
    # Upstream's Vitals screen re-sends the profile height on every edit.
    r = authenticated_client.put(f"/api/v1/vitals/{vid}", json={
        "recorded_date": f"{day}T12:00:00", "weight": 30.0, "height": 40.0})
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert db_session.query(Vitals).filter_by(id=vid).one().height == pytest.approx(40.0)
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] == pytest.approx(85)
    assert row["height_measurement_id"] == g["height_measurement_id"]
    assert row["weight_kg"] == pytest.approx(30.0 * 0.45359237)
    # Re-posting the same height is still recognised against growth_height.
    again = _post(authenticated_client, test_patient.id, measured_on=day,
                  height_cm=85).json()
    assert again["vitals_duplicate"] is True
    assert again["height_measurement_id"] == g["height_measurement_id"]


def test_vitals_height_never_read_even_if_tagged(
    authenticated_client, db_session, test_patient
):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500), gender="M")
    db_session.add(Vitals(patient_id=test_patient.id, recorded_date=datetime.now(),
                          weight=25.0, height=33.0, import_source="growth"))
    db_session.commit()
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] is None
    assert row["height_measurement_id"] is None


def test_height_patch_delete(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500), gender="F")
    today = date.today()
    g = _post(authenticated_client, test_patient.id, measured_on=today.isoformat(),
              weight_kg=12, height_cm=85).json()
    hid = g["height_measurement_id"]
    r = authenticated_client.patch(_heights_url(test_patient.id, hid), json={"height_cm": 86.5})
    assert r.status_code == 200, r.text
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] == pytest.approx(86.5)
    assert row["scores"]["height"] is not None
    yesterday = (today - timedelta(days=1)).isoformat()
    r = authenticated_client.patch(_heights_url(test_patient.id, hid),
                                   json={"measured_on": yesterday})
    assert r.status_code == 200, r.text
    hist = {h["measured_on"]: h for h in _summary(authenticated_client, test_patient.id)["history"]}
    assert hist[yesterday]["height_cm"] == pytest.approx(86.5)
    assert hist[today.isoformat()]["height_cm"] is None
    r = authenticated_client.delete(_heights_url(test_patient.id, hid))
    assert r.status_code == 204
    db_session.expire_all()
    assert db_session.query(GrowthHeight).filter_by(id=hid).count() == 0
    # The vitals row written alongside is upstream data and stays.
    assert db_session.query(Vitals).filter_by(id=g["vitals_id"]).count() == 1
    assert authenticated_client.delete(_heights_url(test_patient.id, hid)).status_code == 404
    assert authenticated_client.patch(
        _heights_url(test_patient.id, hid), json={"height_cm": 80}).status_code == 404


def test_height_patch_validation(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    hid = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat(),
                height_cm=85).json()["height_measurement_id"]
    url = _heights_url(test_patient.id, hid)
    assert authenticated_client.patch(url, json={}).status_code == 422
    assert authenticated_client.patch(url, json={"height_cm": 5}).status_code == 422


def test_cannot_touch_other_patients_height(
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
    row = GrowthHeight(patient_id=p2.id, measured_on=date.today(), height_cm=55)
    db_session.add(row)
    db_session.commit()
    foreign = row.id
    url = _heights_url(test_patient.id, foreign)
    assert authenticated_client.patch(url, json={"height_cm": 99}).status_code == 404
    assert authenticated_client.delete(url).status_code == 404
    db_session.expire_all()
    assert db_session.query(GrowthHeight).filter_by(id=foreign).one().height_cm == 55


def test_other_user_forbidden_heights(client, authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    other = create_random_user(db_session)
    headers = create_user_authentication_headers(
        client=client, username=other["username"], password=other["password"])
    pid = test_patient.id
    for r in (
        client.patch(f"{BASE}/patient/{pid}/heights/1", headers=headers,
                     json={"height_cm": 60}),
        client.delete(f"{BASE}/patient/{pid}/heights/1", headers=headers),
    ):
        assert r.status_code in (403, 404)


def test_growth_height_survives_vitals_delete(
    authenticated_client, db_session, test_patient
):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500), gender="M")
    g = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat(),
              weight_kg=12, height_cm=85).json()
    r = authenticated_client.delete(f"/api/v1/vitals/{g['vitals_id']}")
    assert r.status_code in (200, 204), r.text
    db_session.expire_all()
    gh = db_session.query(GrowthHeight).filter_by(id=g["height_measurement_id"]).one()
    assert gh.height_cm == pytest.approx(85)
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] == pytest.approx(85)
    assert row["weight_kg"] is None


# --- one head / one height per day (finding 9) ---------------------------------------


def test_second_head_same_day_rejected(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=200))
    day = date.today().isoformat()
    first = _post(authenticated_client, test_patient.id, measured_on=day, head_cm=42).json()
    n_vitals = db_session.query(Vitals).count()
    r = _post(authenticated_client, test_patient.id, measured_on=day, head_cm=43, weight_kg=7)
    assert r.status_code == 409
    assert "edit" in r.json()["message"].lower()
    # Nothing was written: the request is rejected before any insert.
    assert db_session.query(Vitals).count() == n_vitals
    assert db_session.query(GrowthMeasurement).count() == 1
    # Re-sending the identical value is a harmless repeat, not a conflict.
    same = _post(authenticated_client, test_patient.id, measured_on=day, head_cm=42)
    assert same.status_code == 200, same.text
    assert same.json()["head_measurement_id"] == first["head_measurement_id"]
    assert db_session.query(GrowthMeasurement).count() == 1


def test_second_height_same_day_rejected(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    day = date.today().isoformat()
    _post(authenticated_client, test_patient.id, measured_on=day, height_cm=85)
    r = _post(authenticated_client, test_patient.id, measured_on=day, height_cm=86)
    assert r.status_code == 409
    assert "edit" in r.json()["message"].lower()
    assert db_session.query(GrowthHeight).count() == 1


def test_patch_onto_occupied_day_rejected(authenticated_client, db_session, test_patient):
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    today = date.today()
    y = (today - timedelta(days=1)).isoformat()
    a = _post(authenticated_client, test_patient.id, measured_on=today.isoformat(),
              head_cm=45, height_cm=85).json()
    _post(authenticated_client, test_patient.id, measured_on=y, head_cm=44, height_cm=84)
    pid = test_patient.id
    r = authenticated_client.patch(
        f"{BASE}/patient/{pid}/measurements/{a['head_measurement_id']}", json={"measured_on": y})
    assert r.status_code == 409
    r = authenticated_client.patch(_heights_url(pid, a["height_measurement_id"]),
                                   json={"measured_on": y})
    assert r.status_code == 409
    # Patching a value on its own day is not a conflict with itself.
    r = authenticated_client.patch(_heights_url(pid, a["height_measurement_id"]),
                                   json={"measured_on": today.isoformat(), "height_cm": 85.5})
    assert r.status_code == 200, r.text


def test_same_day_height_latest_created_wins(authenticated_client, db_session, test_patient):
    # Legacy rows (before the one-per-day rule) must still resolve deterministically.
    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    d = date.today()
    older = GrowthHeight(patient_id=test_patient.id, measured_on=d, height_cm=80,
                         created_at=datetime(2026, 1, 1, 9, 0))
    newer = GrowthHeight(patient_id=test_patient.id, measured_on=d, height_cm=82,
                         created_at=datetime(2026, 1, 1, 10, 0))
    db_session.add_all([newer, older])
    db_session.commit()
    row = _summary(authenticated_client, test_patient.id)["history"][0]
    assert row["height_cm"] == pytest.approx(82)
    assert row["height_measurement_id"] == newer.id


# --- measured_on validation (finding 8) ----------------------------------------------


@pytest.mark.parametrize("field,value", [("weight_kg", 10), ("height_cm", 80), ("head_cm", 45)])
def test_post_rejects_dates_outside_life(authenticated_client, db_session, test_patient,
                                         field, value):
    birth = date.today() - timedelta(days=500)
    _set_birth(db_session, test_patient, birth)
    for d in (birth - timedelta(days=1), date.today() + timedelta(days=1)):
        r = _post(authenticated_client, test_patient.id, measured_on=d.isoformat(),
                  **{field: value})
        assert r.status_code == 422, (d, r.text)
    assert _post(authenticated_client, test_patient.id, measured_on=birth.isoformat(),
                 **{field: value}).status_code == 200


def test_post_rejects_future_in_facility_timezone(
    authenticated_client, db_session, test_patient, monkeypatch
):
    import app.growth.service as svc

    _set_birth(db_session, test_patient, date(2026, 1, 1))
    monkeypatch.setattr(svc, "get_facility_today", lambda: date(2026, 3, 10))
    r = _post(authenticated_client, test_patient.id, measured_on="2026-03-11", weight_kg=5)
    assert r.status_code == 422
    assert _post(authenticated_client, test_patient.id, measured_on="2026-03-10",
                 weight_kg=5).status_code == 200


def test_patch_rejects_dates_outside_life(authenticated_client, db_session, test_patient):
    birth = date.today() - timedelta(days=500)
    _set_birth(db_session, test_patient, birth)
    a = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat(),
              head_cm=45, height_cm=85).json()
    pid = test_patient.id
    for d in (birth - timedelta(days=1), date.today() + timedelta(days=1)):
        r = authenticated_client.patch(
            f"{BASE}/patient/{pid}/measurements/{a['head_measurement_id']}",
            json={"measured_on": d.isoformat()})
        assert r.status_code == 422, r.text
        r = authenticated_client.patch(_heights_url(pid, a["height_measurement_id"]),
                                       json={"measured_on": d.isoformat()})
        assert r.status_code == 422, r.text


# --- activity logging (finding 7) ----------------------------------------------------


def test_post_logs_vitals_create_activity(authenticated_client, db_session, test_patient):
    from app.models.activity_log import ActivityLog

    _set_birth(db_session, test_patient, date.today() - timedelta(days=500))
    vid = _post(authenticated_client, test_patient.id, measured_on=date.today().isoformat(),
                weight_kg=12).json()["vitals_id"]
    db_session.expire_all()
    logs = db_session.query(ActivityLog).filter_by(entity_type="vitals", entity_id=vid).all()
    assert len(logs) == 1
    assert logs[0].action == "created"
