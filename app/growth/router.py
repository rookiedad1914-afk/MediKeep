"""Growth API routes (/api/v1/growth)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api import deps
from app.core.logging.config import get_logger
from app.growth import service
from app.growth.schemas import (
    ChartName,
    CurvesOut,
    GrowthSummary,
    MeasurementIn,
    MeasurementPatch,
    MeasurementResult,
    SexIn,
)

router = APIRouter()
logger = get_logger(__name__, "app")


@router.get("/patient/{patient_id}", response_model=GrowthSummary)
def get_summary(
    patient_id: int = Depends(deps.verify_patient_view_access),
    db: Session = Depends(deps.get_db),
):
    return service.build_summary(db, service.get_patient(db, patient_id))


@router.put("/patient/{patient_id}/sex", response_model=GrowthSummary)
def put_sex(
    body: SexIn,
    patient_id: int = Depends(deps.verify_patient_edit_access),
    db: Session = Depends(deps.get_db),
):
    patient = service.get_patient(db, patient_id)
    service.set_sex(db, patient, body.sex)
    return service.build_summary(db, patient)


@router.post("/patient/{patient_id}/measurements", response_model=MeasurementResult)
def post_measurement(
    body: MeasurementIn,
    patient_id: int = Depends(deps.verify_patient_edit_access),
    db: Session = Depends(deps.get_db),
):
    return service.add_measurement(db, service.get_patient(db, patient_id), body)


@router.patch("/patient/{patient_id}/measurements/{measurement_id}")
def patch_measurement(
    measurement_id: int,
    body: MeasurementPatch,
    patient_id: int = Depends(deps.verify_patient_edit_access),
    db: Session = Depends(deps.get_db),
):
    service.patch_measurement(db, service.get_patient(db, patient_id), measurement_id, body)
    return {"id": measurement_id}


@router.delete("/patient/{patient_id}/measurements/{measurement_id}", status_code=204)
def delete_measurement(
    measurement_id: int,
    patient_id: int = Depends(deps.verify_patient_edit_access),
    db: Session = Depends(deps.get_db),
):
    service.delete_measurement(db, patient_id, measurement_id)
    return Response(status_code=204)


@router.get("/curves/{chart}", response_model=CurvesOut)
def get_curves(
    chart: ChartName,
    sex: Literal["M", "F"] = Query(...),
    current_user=Depends(deps.get_current_user),
):
    return service.curves(chart, sex)
