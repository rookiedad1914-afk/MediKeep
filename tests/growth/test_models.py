from datetime import date

from sqlalchemy import text

from app.growth.models import GrowthMeasurement, GrowthProfile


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
    db_session.commit()
    db_session.execute(text("DELETE FROM patients WHERE id = :i"), {"i": pid})
    db_session.commit()
    assert db_session.query(GrowthMeasurement).filter_by(patient_id=pid).count() == 0
    assert db_session.query(GrowthProfile).filter_by(patient_id=pid).count() == 0
