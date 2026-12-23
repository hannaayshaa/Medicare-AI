from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    UserRole,
    get_hospital_admin_hospital_id,
    require_roles,
)
from app.models.appointment import Appointment
from app.models.patient import Patient
from app.models.user import User
from app.schemas.patient import PatientProfileUpdate, PatientResponse

router = APIRouter(prefix="/api/patients", tags=["Patients"])


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def serialize_patient(p: Patient) -> dict:
    return {
        "id": p.id,
        "user_id": p.user_id,
        "full_name": p.user.full_name if p.user else "",
        "email": p.user.email if p.user else "",
        "phone": p.user.phone if p.user else None,
        "date_of_birth": p.date_of_birth,
        "gender": p.gender,
        "address": p.address,
        "blood_group": p.blood_group,
        "emergency_contact_name": p.emergency_contact_name,
        "emergency_contact_phone": p.emergency_contact_phone,
        "allergies": p.allergies,
        "chronic_conditions": p.chronic_conditions,
        "consent_accepted": p.consent_accepted,
        "created_at": p.created_at,
    }


@router.get("/me/profile", response_model=PatientResponse)
def get_my_patient_profile(
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    pat = db.query(Patient).filter(Patient.user_id == current_user.id).first()
    if not pat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")
    return serialize_patient(pat)


@router.put("/me/profile", response_model=PatientResponse)
def update_my_patient_profile(
    payload: PatientProfileUpdate,
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    pat = db.query(Patient).filter(Patient.user_id == current_user.id).first()
    if not pat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")
    data = payload.model_dump(exclude_unset=True)
    if "full_name" in data:
        current_user.full_name = data.pop("full_name")
    if "phone" in data:
        current_user.phone = data.pop("phone")
    if data.get("consent_accepted") and not pat.consent_accepted_at:
        pat.consent_accepted_at = _utcnow()
    for k, v in data.items():
        setattr(pat, k, v)
    db.commit()
    db.refresh(pat)
    return serialize_patient(pat)


@router.get("/me/dashboard-summary")
def get_patient_dashboard_summary(
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    pat = db.query(Patient).filter(Patient.user_id == current_user.id).first()
    if not pat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")

    today = _utcnow().date()
    appts = (
        db.query(Appointment)
        .filter(Appointment.patient_id == pat.id, Appointment.deleted_at.is_(None))
        .all()
    )
    total = len(appts)
    upcoming = sum(
        1 for a in appts if a.status in ("pending", "confirmed") and a.appointment_date >= today
    )
    completed = sum(1 for a in appts if a.status == "completed")
    cancelled = sum(1 for a in appts if a.status == "cancelled")

    return {
        "total_appointments": total,
        "upcoming_appointments": upcoming,
        "completed_consultations": completed,
        "cancelled_appointments": cancelled,
    }


@router.get("/doctor/my-patients", response_model=List[PatientResponse])
def get_doctor_patients(
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    if not current_user.doctor_profile:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    appts = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == current_user.doctor_profile.id,
            Appointment.deleted_at.is_(None),
        )
        .all()
    )
    seen = {}
    for a in appts:
        if a.patient and a.patient.id not in seen:
            seen[a.patient.id] = serialize_patient(a.patient)
    return list(seen.values())


@router.get("/hospital/list", response_model=List[PatientResponse])
def get_hospital_patients(
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    hospital_id = get_hospital_admin_hospital_id(db, current_user)
    appts = (
        db.query(Appointment)
        .filter(Appointment.hospital_id == hospital_id, Appointment.deleted_at.is_(None))
        .all()
    )
    seen = {}
    for a in appts:
        if a.patient and a.patient.id not in seen:
            seen[a.patient.id] = serialize_patient(a.patient)
    return list(seen.values())
