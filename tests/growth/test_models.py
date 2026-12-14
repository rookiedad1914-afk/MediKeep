from datetime import date

from sqlalchemy import text

from app.growth.models import GrowthHeight, GrowthMeasurement, GrowthProfile
from app.models.clinical import Vitals


def test_growth_tables_created(db_session, test_patient):
    db_session.add(
        GrowthMeasurement(
            patient_id=test_patient.id,
            measured_on=date(2026, 1, 2),
            head_circumference_cm=35.5,
        )
    )
    db_session.commit()
    row = db_session.query(GrowthMeasurement).filter_by(patient_id=test_patient.id).one()
    assert row.head_circumference_cm == 35.5
    assert row.created_at is not None


def test_cascade_on_patient_delete(db_session, test_patient):
    pid = test_patient.id
    db_session.execute(text("PRAGMA foreign_keys=ON"))
    db_session.add(GrowthProfile(patient_id=pid, sex="F"))
    db_session.add(
        GrowthMeasurement(
            patient_id=pid, measured_on=date(2026, 1, 2), head_circumference_cm=35.0
        )
    )
    db_session.add(GrowthHeight(patient_id=pid, measured_on=date(2026, 1, 2), height_cm=50))
    db_session.commit()
    db_session.execute(text("DELETE FROM patients WHERE id = :i"), {"i": pid})
    db_session.commit()
    assert db_session.query(GrowthMeasurement).filter_by(patient_id=pid).count() == 0
    assert db_session.query(GrowthHeight).filter_by(patient_id=pid).count() == 0
    assert db_session.query(GrowthProfile).filter_by(patient_id=pid).count() == 0


def test_growth_height_vitals_fk_set_null(db_session, test_patient):
    from datetime import datetime

    db_session.execute(text("PRAGMA foreign_keys=ON"))
    v = Vitals(patient_id=test_patient.id, recorded_date=datetime(2026, 1, 2, 12), weight=20.0)
    db_session.add(v)
    db_session.commit()
    h = GrowthHeight(patient_id=test_patient.id, measured_on=date(2026, 1, 2),
                     height_cm=50, vitals_id=v.id)
    db_session.add(h)
    db_session.commit()
    db_session.execute(text("DELETE FROM vitals WHERE id = :i"), {"i": v.id})
    db_session.commit()
    db_session.expire_all()
    row = db_session.query(GrowthHeight).filter_by(id=h.id).one()
    assert row.vitals_id is None and row.height_cm == 50
