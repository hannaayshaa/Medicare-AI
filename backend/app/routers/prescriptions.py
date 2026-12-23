from typing import List

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import UserRole, get_current_user, require_roles
from app.models.prescription import Prescription
from app.models.user import User
from app.schemas.prescription import PrescriptionCreate, PrescriptionResponse
from app.services.medical_record_service import (
    build_prescription_pdf_bytes,
    create_prescription,
    serialize_prescription,
)

router = APIRouter(prefix="/api/prescriptions", tags=["Prescriptions"])


@router.post("", response_model=PrescriptionResponse, status_code=status.HTTP_201_CREATED)
def api_create_prescription(
    payload: PrescriptionCreate,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    if not current_user.doctor_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    rx = create_prescription(db, current_user.doctor_profile.id, current_user.id, payload)
    return serialize_prescription(rx)


@router.get("", response_model=List[PrescriptionResponse])
def api_list_prescriptions(
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    q = db.query(Prescription)
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        q = q.filter(Prescription.patient_id == current_user.patient_profile.id)
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile:
            return []
        q = q.filter(Prescription.doctor_id == current_user.doctor_profile.id)

    rows = q.order_by(Prescription.issued_date.desc(), Prescription.id.desc()).all()
    return [serialize_prescription(r) for r in rows]


@router.get("/{prescription_id}", response_model=PrescriptionResponse)
def api_get_prescription(
    prescription_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rx = db.query(Prescription).filter(Prescription.id == prescription_id).first()
    if not rx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found.")

    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or rx.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile or rx.doctor_id != current_user.doctor_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    return serialize_prescription(rx)


@router.get("/{prescription_id}/pdf")
def api_download_prescription_pdf(
    prescription_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rx = db.query(Prescription).filter(Prescription.id == prescription_id).first()
    if not rx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription not found.")
    pdf_bytes = build_prescription_pdf_bytes(db, rx, current_user)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{rx.prescription_code}.pdf"'
        },
    )
