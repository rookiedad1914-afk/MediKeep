"""Growth module tables (own Alembic branch 'growth')."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
)

from app.models.base import Base, get_utc_now


class GrowthProfile(Base):
    """Chart sex for a patient (upstream patients.gender is never written)."""

    __tablename__ = "growth_profile"
    __table_args__ = (CheckConstraint("sex IN ('M','F')", name="ck_growth_profile_sex"),)

    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"), primary_key=True
    )
    sex = Column(String(1), nullable=False)
    updated_at = Column(
        DateTime(timezone=True), default=get_utc_now, onupdate=get_utc_now
    )


class GrowthMeasurement(Base):
    """Head circumference reading (cm)."""

    __tablename__ = "growth_measurement"

    id = Column(Integer, primary_key=True)
    patient_id = Column(
        Integer,
        ForeignKey("patients.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    measured_on = Column(Date, nullable=False)
    head_circumference_cm = Column(Float, nullable=False)
    created_at = Column(DateTime(timezone=True), default=get_utc_now)
