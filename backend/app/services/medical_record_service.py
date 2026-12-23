from datetime import datetime, timezone
import secrets
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import UserRole
from app.models.appointment import Appointment
from app.models.medical_record import ConsultationRecord, MedicalDocument
from app.models.prescription import Prescription, PrescriptionItem
from app.models.user import User
from app.schemas.prescription import ConsultationRecordCreate, PrescriptionCreate
from app.services.notification_service import create_and_dispatch_notification
from app.utils.audit import write_audit_log
from app.utils.pdf_generator import generate_prescription_pdf


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_or_update_consultation_record(
    db: Session,
    doctor_id: int,
    actor_user_id: int,
    payload: ConsultationRecordCreate,
) -> ConsultationRecord:
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == payload.appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    if appt.doctor_id != doctor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only record consultations for your own appointments.",
        )

    record = (
        db.query(ConsultationRecord)
        .filter(ConsultationRecord.appointment_id == appt.id)
        .first()
    )
    if record:
        record.chief_complaint = payload.chief_complaint
        record.clinical_notes = payload.clinical_notes
        record.vitals = payload.vitals
        record.diagnosis_summary = payload.diagnosis_summary
        record.follow_up_date = payload.follow_up_date
        record.follow_up_instructions = payload.follow_up_instructions
    else:
        record = ConsultationRecord(
            appointment_id=appt.id,
            patient_id=appt.patient_id,
            doctor_id=appt.doctor_id,
            hospital_id=appt.hospital_id,
            chief_complaint=payload.chief_complaint,
            clinical_notes=payload.clinical_notes,
            vitals=payload.vitals,
            diagnosis_summary=payload.diagnosis_summary,
            follow_up_date=payload.follow_up_date,
            follow_up_instructions=payload.follow_up_instructions,
        )
        db.add(record)

    if payload.mark_completed and appt.status != "completed":
        appt.status = "completed"
        appt.completed_at = _utcnow()

    db.flush()
    write_audit_log(
        db,
        action="CONSULTATION_RECORD_SAVED",
        resource_type="consultation_record",
        resource_id=str(record.id),
        actor_user_id=actor_user_id,
        actor_role="doctor",
        hospital_id=appt.hospital_id,
        details={"appointment_id": appt.id, "patient_id": appt.patient_id},
    )
    db.commit()
    db.refresh(record)
    return record


def create_prescription(
    db: Session,
    doctor_id: int,
    actor_user_id: int,
    payload: PrescriptionCreate,
) -> Prescription:
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == payload.appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    if appt.doctor_id != doctor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only issue prescriptions for your own consultations.",
        )

    existing = db.query(Prescription).filter(Prescription.appointment_id == appt.id).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A prescription has already been issued for this appointment.",
        )

    consult = (
        db.query(ConsultationRecord)
        .filter(ConsultationRecord.appointment_id == appt.id)
        .first()
    )

    code = f"RX-{_utcnow().year}-{secrets.token_hex(3).upper()}"
    rx = Prescription(
        prescription_code=code,
        consultation_record_id=consult.id if consult else None,
        appointment_id=appt.id,
        patient_id=appt.patient_id,
        doctor_id=appt.doctor_id,
        hospital_id=appt.hospital_id,
        issued_date=_utcnow().date(),
        doctor_notes=payload.doctor_notes,
        valid_until=payload.valid_until,
    )
    db.add(rx)
    db.flush()

    for item in payload.items:
        db.add(
            PrescriptionItem(
                prescription_id=rx.id,
                medicine_name=item.medicine_name,
                dosage=item.dosage,
                frequency=item.frequency,
                duration=item.duration,
                instructions=item.instructions,
            )
        )

    if appt.patient and appt.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=appt.patient.user_id,
            notification_type="prescription_ready",
            title="New Prescription Available",
            message=(
                f"Dr. {appt.doctor.user.full_name} issued prescription {code} for "
                f"appointment {appt.appointment_code}. You can view and download it as PDF."
            ),
            hospital_id=appt.hospital_id,
            appointment_id=appt.id,
        )

    write_audit_log(
        db,
        action="PRESCRIPTION_CREATED",
        resource_type="prescription",
        resource_id=str(rx.id),
        actor_user_id=actor_user_id,
        actor_role="doctor",
        hospital_id=appt.hospital_id,
        details={"prescription_code": code, "patient_id": appt.patient_id},
    )
    db.commit()
    db.refresh(rx)
    return rx


def authorize_patient_record_access(
    db: Session,
    user: User,
    target_patient_id: int,
    action: str = "VIEW_MEDICAL_RECORD",
) -> None:
    """Enforce strict privacy access controls for patient medical records."""
    if user.role == UserRole.PATIENT.value:
        if not user.patient_profile or user.patient_profile.id != target_patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: you may only access your own medical records.",
            )
        return

    if user.role == UserRole.DOCTOR.value:
        if not user.doctor_profile:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor profile missing.")
        has_consult = (
            db.query(Appointment)
            .filter(
                Appointment.doctor_id == user.doctor_profile.id,
                Appointment.patient_id == target_patient_id,
                Appointment.status.in_(["confirmed", "rescheduled", "completed", "pending"]),
                Appointment.deleted_at.is_(None),
            )
            .first()
        )
        if not has_consult:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: no authorized consultation relationship with this patient.",
            )
        write_audit_log(
            db,
            action=action,
            resource_type="patient_records",
            resource_id=str(target_patient_id),
            actor_user_id=user.id,
            actor_role=user.role,
        )
        db.commit()
        return

    # Platform Admin and Hospital Admin do NOT receive unrestricted clinical medical record access
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: clinical medical records are restricted to the patient and treating doctors.",
    )


def build_prescription_pdf_bytes(db: Session, rx: Prescription, actor: User) -> bytes:
    # Check access
    if actor.role == UserRole.PATIENT.value:
        if not actor.patient_profile or rx.patient_id != actor.patient_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif actor.role == UserRole.DOCTOR.value:
        if not actor.doctor_profile or rx.doctor_id != actor.doctor_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    data = {
        "prescription_code": rx.prescription_code,
        "issued_date": rx.issued_date.isoformat(),
        "valid_until": rx.valid_until.isoformat() if rx.valid_until else None,
        "hospital_name": rx.hospital.name if rx.hospital else "MediCare AI Partner Hospital",
        "hospital_address": rx.hospital.address if rx.hospital else "",
        "hospital_phone": rx.hospital.phone if rx.hospital else "",
        "patient_name": rx.patient.user.full_name if rx.patient and rx.patient.user else "",
        "patient_phone": rx.patient.user.phone if rx.patient and rx.patient.user else "",
        "doctor_name": rx.doctor.user.full_name if rx.doctor and rx.doctor.user else "",
        "doctor_specialization": rx.doctor.specialization if rx.doctor else "",
        "appointment_code": rx.appointment.appointment_code if rx.appointment else "",
        "doctor_notes": rx.doctor_notes,
        "items": [
            {
                "medicine_name": it.medicine_name,
                "dosage": it.dosage,
                "frequency": it.frequency,
                "duration": it.duration,
                "instructions": it.instructions,
            }
            for it in rx.items
        ],
    }

    write_audit_log(
        db,
        action="PRESCRIPTION_PDF_DOWNLOADED",
        resource_type="prescription",
        resource_id=str(rx.id),
        actor_user_id=actor.id,
        actor_role=actor.role,
        hospital_id=rx.hospital_id,
    )
    db.commit()
    return generate_prescription_pdf(data)


def serialize_prescription(rx: Prescription) -> dict:
    return {
        "id": rx.id,
        "prescription_code": rx.prescription_code,
        "appointment_id": rx.appointment_id,
        "patient_id": rx.patient_id,
        "patient_name": rx.patient.user.full_name if rx.patient and rx.patient.user else "",
        "doctor_id": rx.doctor_id,
        "doctor_name": rx.doctor.user.full_name if rx.doctor and rx.doctor.user else "",
        "doctor_specialization": rx.doctor.specialization if rx.doctor else None,
        "hospital_id": rx.hospital_id,
        "hospital_name": rx.hospital.name if rx.hospital else "",
        "issued_date": rx.issued_date,
        "doctor_notes": rx.doctor_notes,
        "valid_until": rx.valid_until,
        "items": [
            {
                "id": it.id,
                "medicine_name": it.medicine_name,
                "dosage": it.dosage,
                "frequency": it.frequency,
                "duration": it.duration,
                "instructions": it.instructions,
            }
            for it in rx.items
        ],
        "created_at": rx.created_at,
    }


def serialize_consultation_record(rec: ConsultationRecord) -> dict:
    return {
        "id": rec.id,
        "appointment_id": rec.appointment_id,
        "appointment_code": rec.appointment.appointment_code if rec.appointment else None,
        "patient_id": rec.patient_id,
        "patient_name": rec.patient.user.full_name if rec.patient and rec.patient.user else "",
        "doctor_id": rec.doctor_id,
        "doctor_name": rec.doctor.user.full_name if rec.doctor and rec.doctor.user else "",
        "hospital_id": rec.hospital_id,
        "hospital_name": rec.hospital.name if rec.hospital else "",
        "chief_complaint": rec.chief_complaint,
        "clinical_notes": rec.clinical_notes,
        "vitals": rec.vitals,
        "diagnosis_summary": rec.diagnosis_summary,
        "follow_up_date": rec.follow_up_date,
        "follow_up_instructions": rec.follow_up_instructions,
        "created_at": rec.created_at,
    }
