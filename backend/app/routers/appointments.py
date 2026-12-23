from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    UserRole,
    get_current_user,
    get_hospital_admin_hospital_id,
    require_roles,
)
from app.models.appointment import Appointment
from app.models.user import User
from app.schemas.appointment import (
    AppointmentCancelRequest,
    AppointmentCreate,
    AppointmentRescheduleRequest,
    AppointmentResponse,
    AppointmentStatusUpdate,
    RecommendationRequest,
    RecommendedDoctorSlot,
)
from app.services.appointment_service import (
    book_appointment,
    cancel_appointment,
    reschedule_appointment,
    serialize_appointment,
)
from app.services.notification_service import create_and_dispatch_notification
from app.services.recommendation_service import recommend_appointments
from app.utils.audit import write_audit_log

router = APIRouter(prefix="/api/appointments", tags=["Appointments"])


@router.post("/recommendations", response_model=List[RecommendedDoctorSlot])
def api_recommend_appointments(
    payload: RecommendationRequest,
    db: Session = Depends(get_db),
):
    return recommend_appointments(db, payload)


@router.post("", response_model=AppointmentResponse, status_code=status.HTTP_201_CREATED)
def api_book_appointment(
    payload: AppointmentCreate,
    request: Request,
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    if not current_user.patient_profile:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Patient profile not found for this account.",
        )
    ip = request.client.host if request.client else None
    appt = book_appointment(db, current_user.patient_profile, payload, ip_address=ip)
    return serialize_appointment(db, appt)


@router.get("", response_model=List[AppointmentResponse])
def api_list_appointments(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    appointment_date: Optional[date] = Query(default=None),
    hospital_id: Optional[int] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Appointment).filter(Appointment.deleted_at.is_(None))

    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        q = q.filter(Appointment.patient_id == current_user.patient_profile.id)
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile:
            return []
        q = q.filter(Appointment.doctor_id == current_user.doctor_profile.id)
        if hospital_id:
            q = q.filter(Appointment.hospital_id == hospital_id)
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        admin_hosp_id = get_hospital_admin_hospital_id(db, current_user)
        q = q.filter(Appointment.hospital_id == admin_hosp_id)
    elif current_user.role == UserRole.PLATFORM_ADMIN.value:
        if hospital_id:
            q = q.filter(Appointment.hospital_id == hospital_id)

    if status_filter:
        q = q.filter(Appointment.status == status_filter)
    if appointment_date:
        q = q.filter(Appointment.appointment_date == appointment_date)

    appts = (
        q.order_by(Appointment.appointment_date.desc(), Appointment.start_time.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [serialize_appointment(db, a) for a in appts]


@router.get("/{appointment_id}", response_model=AppointmentResponse)
def api_get_appointment(
    appointment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    _authorize_appointment_access(db, current_user, appt)
    return serialize_appointment(db, appt)


@router.post("/{appointment_id}/cancel", response_model=AppointmentResponse)
def api_cancel_appointment(
    appointment_id: int,
    payload: AppointmentCancelRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    _authorize_appointment_access(db, current_user, appt)
    updated = cancel_appointment(
        db,
        appt,
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        reason=payload.cancellation_reason,
    )
    return serialize_appointment(db, updated)


@router.post("/{appointment_id}/reschedule", response_model=AppointmentResponse)
def api_reschedule_appointment(
    appointment_id: int,
    payload: AppointmentRescheduleRequest,
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    _authorize_appointment_access(db, current_user, appt)
    new_appt = reschedule_appointment(
        db,
        appt,
        new_slot_id=payload.new_slot_id,
        actor_user_id=current_user.id,
        reason=payload.reason,
    )
    return serialize_appointment(db, new_appt)


@router.patch("/{appointment_id}/status", response_model=AppointmentResponse)
def api_update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusUpdate,
    current_user: User = Depends(
        require_roles(UserRole.DOCTOR, UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)
    ),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    _authorize_appointment_access(db, current_user, appt)
    if payload.status == "cancelled":
        updated = cancel_appointment(
            db,
            appt,
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            reason=payload.notes or "Cancelled by staff",
        )
        return serialize_appointment(db, updated)

    appt.status = payload.status
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if payload.status == "confirmed":
        appt.confirmed_at = now
        if appt.patient and appt.patient.user:
            hosp_name = appt.hospital.name if appt.hospital else "Hospital"
            doc_name = appt.doctor.user.full_name if appt.doctor and appt.doctor.user else "Doctor"
            create_and_dispatch_notification(
                db,
                user_id=appt.patient.user_id,
                notification_type="appointment_confirmation",
                title="Hospital Approved Your Appointment",
                message=(
                    f"{hosp_name} has approved your appointment {appt.appointment_code} with "
                    f"{doc_name} on {appt.appointment_date.isoformat()} at {appt.start_time.strftime('%H:%M')}."
                ),
                hospital_id=appt.hospital_id,
                appointment_id=appt.id,
            )
    elif payload.status == "rejected":
        if appt.slot:
            appt.slot.is_booked = False
        if appt.patient and appt.patient.user:
            hosp_name = appt.hospital.name if appt.hospital else "Hospital"
            create_and_dispatch_notification(
                db,
                user_id=appt.patient.user_id,
                notification_type="appointment_rejected",
                title="Appointment Request Declined",
                message=(
                    f"{hosp_name} could not approve appointment {appt.appointment_code} "
                    f"for {appt.appointment_date.isoformat()}. Please choose another slot."
                ),
                hospital_id=appt.hospital_id,
                appointment_id=appt.id,
            )
    elif payload.status == "completed":
        appt.completed_at = now

    write_audit_log(
        db,
        action=f"APPOINTMENT_STATUS_{payload.status.upper()}",
        resource_type="appointment",
        resource_id=str(appt.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=appt.hospital_id,
    )
    db.commit()
    db.refresh(appt)
    return serialize_appointment(db, appt)


def _authorize_appointment_access(db: Session, user: User, appt: Appointment) -> None:
    if user.role == UserRole.PLATFORM_ADMIN.value:
        return
    if user.role == UserRole.PATIENT.value:
        if user.patient_profile and appt.patient_id == user.patient_profile.id:
            return
    elif user.role == UserRole.DOCTOR.value:
        if user.doctor_profile and appt.doctor_id == user.doctor_profile.id:
            return
    elif user.role == UserRole.HOSPITAL_ADMIN.value:
        hosp_id = get_hospital_admin_hospital_id(db, user)
        if appt.hospital_id == hosp_id:
            return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not authorized to access or modify this appointment.",
    )
