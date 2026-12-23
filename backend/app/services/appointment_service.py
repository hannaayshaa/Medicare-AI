from datetime import date, datetime, time, timedelta, timezone
import secrets
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.appointment import Appointment, AppointmentSlot, DoctorAvailability
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital, HospitalAdmin
from app.models.patient import Patient
from app.models.queue import QueueToken
from app.schemas.appointment import AppointmentCreate
from app.schemas.doctor import AvailabilityCreate, BlockDateRequest, SlotGenerateRequest
from app.services.notification_service import create_and_dispatch_notification
from app.utils.audit import write_audit_log


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _generate_appointment_code() -> str:
    year = _utcnow().year
    rand = secrets.token_hex(3).upper()
    return f"MC-{year}-{rand}"


def generate_slots_for_window(
    db: Session,
    doctor_id: int,
    hospital_id: int,
    availability_id: Optional[int],
    start_date: date,
    end_date: date,
    start_time: time,
    end_time: time,
    slot_duration_minutes: int,
    consultation_type: str = "both",
    day_of_week: Optional[int] = None,
) -> int:
    created = 0
    curr = start_date
    while curr <= end_date:
        if day_of_week is None or curr.weekday() == day_of_week:
            # Check if whole day is blocked
            blocked_day = (
                db.query(DoctorAvailability)
                .filter(
                    DoctorAvailability.doctor_id == doctor_id,
                    DoctorAvailability.hospital_id == hospital_id,
                    DoctorAvailability.specific_date == curr,
                    DoctorAvailability.is_blocked.is_(True),
                    DoctorAvailability.is_active.is_(True),
                )
                .first()
            )
            if not blocked_day:
                dt_cursor = datetime.combine(curr, start_time)
                dt_end = datetime.combine(curr, end_time)
                delta = timedelta(minutes=slot_duration_minutes)
                while dt_cursor + delta <= dt_end:
                    s_t = dt_cursor.time()
                    e_t = (dt_cursor + delta).time()
                    exists = (
                        db.query(AppointmentSlot)
                        .filter(
                            AppointmentSlot.doctor_id == doctor_id,
                            AppointmentSlot.hospital_id == hospital_id,
                            AppointmentSlot.slot_date == curr,
                            AppointmentSlot.start_time == s_t,
                        )
                        .first()
                    )
                    if not exists:
                        slot = AppointmentSlot(
                            doctor_id=doctor_id,
                            hospital_id=hospital_id,
                            availability_id=availability_id,
                            slot_date=curr,
                            start_time=s_t,
                            end_time=e_t,
                            consultation_type=consultation_type,
                            is_booked=False,
                            is_blocked=False,
                        )
                        db.add(slot)
                        created += 1
                    dt_cursor += delta
        curr += timedelta(days=1)
    return created


def create_doctor_availability(
    db: Session, doctor_id: int, payload: AvailabilityCreate
) -> DoctorAvailability:
    if payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End time must be after start time.",
        )

    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == doctor_id,
            DoctorHospital.hospital_id == payload.hospital_id,
            DoctorHospital.deleted_at.is_(None),
        )
        .first()
    )
    if not assoc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Doctor is not associated with the selected hospital.",
        )

    avail = DoctorAvailability(
        doctor_id=doctor_id,
        hospital_id=payload.hospital_id,
        day_of_week=payload.day_of_week,
        specific_date=payload.specific_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        slot_duration_minutes=payload.slot_duration_minutes,
        is_blocked=payload.is_blocked,
        block_reason=payload.block_reason,
        consultation_type=payload.consultation_type,
        is_active=True,
    )
    db.add(avail)
    db.flush()

    today = _utcnow().date()
    if not payload.is_blocked:
        if payload.specific_date:
            generate_slots_for_window(
                db,
                doctor_id=doctor_id,
                hospital_id=payload.hospital_id,
                availability_id=avail.id,
                start_date=payload.specific_date,
                end_date=payload.specific_date,
                start_time=payload.start_time,
                end_time=payload.end_time,
                slot_duration_minutes=payload.slot_duration_minutes,
                consultation_type=payload.consultation_type,
            )
        elif payload.day_of_week is not None:
            generate_slots_for_window(
                db,
                doctor_id=doctor_id,
                hospital_id=payload.hospital_id,
                availability_id=avail.id,
                start_date=today,
                end_date=today + timedelta(days=payload.generate_days_ahead),
                start_time=payload.start_time,
                end_time=payload.end_time,
                slot_duration_minutes=payload.slot_duration_minutes,
                consultation_type=payload.consultation_type,
                day_of_week=payload.day_of_week,
            )

    db.commit()
    db.refresh(avail)
    return avail


def generate_slots_custom(db: Session, doctor_id: int, payload: SlotGenerateRequest) -> int:
    if payload.end_date < payload.start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End date must be on or after start date.",
        )
    if payload.end_time <= payload.start_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="End time must be after start time.",
        )
    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == doctor_id,
            DoctorHospital.hospital_id == payload.hospital_id,
            DoctorHospital.deleted_at.is_(None),
        )
        .first()
    )
    if not assoc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Doctor is not associated with the selected hospital.",
        )
    count = generate_slots_for_window(
        db,
        doctor_id=doctor_id,
        hospital_id=payload.hospital_id,
        availability_id=None,
        start_date=payload.start_date,
        end_date=payload.end_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        slot_duration_minutes=payload.slot_duration_minutes,
        consultation_type=payload.consultation_type,
    )
    db.commit()
    return count


def block_doctor_date(db: Session, doctor_id: int, payload: BlockDateRequest) -> int:
    s_t = payload.start_time or time(0, 0)
    e_t = payload.end_time or time(23, 59)

    avail = DoctorAvailability(
        doctor_id=doctor_id,
        hospital_id=payload.hospital_id,
        specific_date=payload.block_date,
        start_time=s_t,
        end_time=e_t,
        slot_duration_minutes=30,
        is_blocked=True,
        block_reason=payload.reason,
        consultation_type="both",
        is_active=True,
    )
    db.add(avail)

    slots_q = db.query(AppointmentSlot).filter(
        AppointmentSlot.doctor_id == doctor_id,
        AppointmentSlot.hospital_id == payload.hospital_id,
        AppointmentSlot.slot_date == payload.block_date,
        AppointmentSlot.is_booked.is_(False),
    )
    if payload.start_time and payload.end_time:
        slots_q = slots_q.filter(
            AppointmentSlot.start_time >= payload.start_time,
            AppointmentSlot.end_time <= payload.end_time,
        )

    blocked_count = 0
    for s in slots_q.all():
        s.is_blocked = True
        blocked_count += 1

    db.commit()
    return blocked_count


def book_appointment(
    db: Session,
    patient: Patient,
    payload: AppointmentCreate,
    rescheduled_from_id: Optional[int] = None,
    ip_address: Optional[str] = None,
) -> Appointment:
    hospital = (
        db.query(Hospital)
        .filter(
            Hospital.id == payload.hospital_id,
            Hospital.deleted_at.is_(None),
            Hospital.status == "approved",
        )
        .first()
    )
    if not hospital:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected hospital is not available.",
        )

    doctor = (
        db.query(Doctor)
        .filter(
            Doctor.id == payload.doctor_id,
            Doctor.deleted_at.is_(None),
            Doctor.approval_status == "approved",
        )
        .first()
    )
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected doctor is not approved or not available.",
        )

    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == doctor.id,
            DoctorHospital.hospital_id == hospital.id,
            DoctorHospital.approval_status == "approved",
            DoctorHospital.deleted_at.is_(None),
        )
        .first()
    )
    if not assoc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Selected doctor is not affiliated with this hospital.",
        )

    department_id = payload.department_id or assoc.department_id
    if department_id:
        dept = (
            db.query(Department)
            .filter(
                Department.id == department_id,
                Department.hospital_id == hospital.id,
                Department.deleted_at.is_(None),
            )
            .first()
        )
        if not dept:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected department does not belong to this hospital.",
            )

    # Row-level lock on slot inside transaction to strictly prevent simultaneous bookings
    slot = (
        db.query(AppointmentSlot)
        .filter(
            AppointmentSlot.id == payload.slot_id,
            AppointmentSlot.doctor_id == doctor.id,
            AppointmentSlot.hospital_id == hospital.id,
        )
        .with_for_update()
        .first()
    )
    if not slot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment slot not found for this doctor and hospital.",
        )

    if slot.is_booked or slot.is_blocked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This appointment slot is no longer available. Please select another slot.",
        )

    today = _utcnow().date()
    if slot.slot_date < today:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot book an appointment in the past.",
        )

    if slot.consultation_type != "both" and slot.consultation_type != payload.consultation_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"This slot only supports {slot.consultation_type.replace('_', ' ')} consultations.",
        )

    # Prevent overlapping doctor appointments across any hospital
    doc_overlap = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date == slot.slot_date,
            Appointment.status.in_(["pending", "confirmed"]),
            Appointment.deleted_at.is_(None),
            and_(
                Appointment.start_time < slot.end_time,
                Appointment.end_time > slot.start_time,
            ),
        )
        .first()
    )
    if doc_overlap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This appointment slot is no longer available. Please select another slot.",
        )

    # Prevent overlapping patient appointments
    patient_overlap = (
        db.query(Appointment)
        .filter(
            Appointment.patient_id == patient.id,
            Appointment.appointment_date == slot.slot_date,
            Appointment.status.in_(["pending", "confirmed"]),
            Appointment.deleted_at.is_(None),
            and_(
                Appointment.start_time < slot.end_time,
                Appointment.end_time > slot.start_time,
            ),
        )
        .first()
    )
    if patient_overlap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an appointment scheduled during this time window.",
        )

    slot.is_booked = True
    now = _utcnow()
    appt = Appointment(
        appointment_code=_generate_appointment_code(),
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        department_id=department_id,
        slot_id=slot.id,
        appointment_date=slot.slot_date,
        start_time=slot.start_time,
        end_time=slot.end_time,
        consultation_type=payload.consultation_type,
        status="pending",
        reason=payload.reason,
        symptoms_summary=payload.symptoms_summary,
        booked_at=now,
        confirmed_at=None,
        rescheduled_from_id=rescheduled_from_id,
    )
    db.add(appt)
    db.flush()

    if patient.user:
        create_and_dispatch_notification(
            db,
            user_id=patient.user_id,
            notification_type="appointment_requested",
            title="Appointment Submitted (Pending Hospital Approval)",
            message=(
                f"Your appointment {appt.appointment_code} with {doctor.user.full_name} "
                f"at {hospital.name} on {appt.appointment_date.isoformat()} at "
                f"{appt.start_time.strftime('%H:%M')} has been sent to the hospital for approval."
            ),
            hospital_id=hospital.id,
            appointment_id=appt.id,
        )

    # Notify all active administrators of the chosen hospital
    hosp_admins = (
        db.query(HospitalAdmin)
        .filter(HospitalAdmin.hospital_id == hospital.id, HospitalAdmin.deleted_at.is_(None))
        .all()
    )
    for ha in hosp_admins:
        create_and_dispatch_notification(
            db,
            user_id=ha.user_id,
            notification_type="hospital_approval_needed",
            title="New Patient Appointment Request",
            message=(
                f"{patient.user.full_name} ({patient.user.email}) booked appointment "
                f"{appt.appointment_code} with {doctor.user.full_name} on "
                f"{appt.appointment_date.isoformat()} at {appt.start_time.strftime('%H:%M')}. "
                f"Please approve or manage this request."
            ),
            hospital_id=hospital.id,
            appointment_id=appt.id,
        )

    if doctor.user:
        create_and_dispatch_notification(
            db,
            user_id=doctor.user_id,
            notification_type="appointment_booked",
            title="New Appointment Request",
            message=(
                f"New {appt.consultation_type.replace('_', ' ')} appointment {appt.appointment_code} "
                f"requested by {patient.user.full_name} for {appt.appointment_date.isoformat()} "
                f"at {appt.start_time.strftime('%H:%M')} ({hospital.name})."
            ),
            hospital_id=hospital.id,
            appointment_id=appt.id,
        )

    write_audit_log(
        db,
        action="APPOINTMENT_BOOKED",
        resource_type="appointment",
        resource_id=str(appt.id),
        actor_user_id=patient.user_id,
        actor_role="patient",
        hospital_id=hospital.id,
        details={"appointment_code": appt.appointment_code, "slot_id": slot.id},
        ip_address=ip_address,
    )

    db.commit()
    db.refresh(appt)
    return appt


def cancel_appointment(
    db: Session,
    appointment: Appointment,
    actor_user_id: int,
    actor_role: str,
    reason: Optional[str] = None,
) -> Appointment:
    if appointment.status in ("completed", "cancelled", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel an appointment with status '{appointment.status}'.",
        )

    appointment.status = "cancelled"
    appointment.cancellation_reason = reason or "Cancelled"
    appointment.cancelled_by = actor_user_id

    if appointment.slot_id:
        slot = db.query(AppointmentSlot).filter(AppointmentSlot.id == appointment.slot_id).first()
        if slot:
            slot.is_booked = False

    if appointment.queue_token and appointment.queue_token.status in ("waiting", "called"):
        appointment.queue_token.status = "cancelled"

    if appointment.patient and appointment.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=appointment.patient.user_id,
            notification_type="appointment_cancellation",
            title="Appointment Cancelled",
            message=(
                f"Appointment {appointment.appointment_code} on "
                f"{appointment.appointment_date.isoformat()} has been cancelled. "
                f"Reason: {appointment.cancellation_reason}"
            ),
            hospital_id=appointment.hospital_id,
            appointment_id=appointment.id,
        )

    if appointment.doctor and appointment.doctor.user:
        create_and_dispatch_notification(
            db,
            user_id=appointment.doctor.user_id,
            notification_type="appointment_cancellation",
            title="Appointment Cancelled",
            message=(
                f"Appointment {appointment.appointment_code} scheduled for "
                f"{appointment.appointment_date.isoformat()} at "
                f"{appointment.start_time.strftime('%H:%M')} was cancelled."
            ),
            hospital_id=appointment.hospital_id,
            appointment_id=appointment.id,
        )

    write_audit_log(
        db,
        action="APPOINTMENT_CANCELLED",
        resource_type="appointment",
        resource_id=str(appointment.id),
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        hospital_id=appointment.hospital_id,
        details={"reason": appointment.cancellation_reason},
    )
    db.commit()
    db.refresh(appointment)
    return appointment


def reschedule_appointment(
    db: Session,
    old_appointment: Appointment,
    new_slot_id: int,
    actor_user_id: int,
    reason: Optional[str] = None,
) -> Appointment:
    if old_appointment.status in ("completed", "cancelled", "rejected"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot reschedule an appointment with status '{old_appointment.status}'.",
        )

    # Release old slot first inside transaction, mark old appointment rescheduled
    if old_appointment.slot_id:
        old_slot = (
            db.query(AppointmentSlot)
            .filter(AppointmentSlot.id == old_appointment.slot_id)
            .first()
        )
        if old_slot:
            old_slot.is_booked = False

    old_appointment.status = "rescheduled"
    old_appointment.cancellation_reason = reason or "Rescheduled to new slot"

    new_slot = db.query(AppointmentSlot).filter(AppointmentSlot.id == new_slot_id).first()
    if not new_slot:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="New appointment slot not found.",
        )

    payload = AppointmentCreate(
        hospital_id=new_slot.hospital_id,
        department_id=old_appointment.department_id,
        doctor_id=new_slot.doctor_id,
        slot_id=new_slot_id,
        consultation_type=old_appointment.consultation_type,
        reason=old_appointment.reason,
        symptoms_summary=old_appointment.symptoms_summary,
    )

    new_appt = book_appointment(
        db,
        patient=old_appointment.patient,
        payload=payload,
        rescheduled_from_id=old_appointment.id,
    )

    if old_appointment.patient and old_appointment.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=old_appointment.patient.user_id,
            notification_type="appointment_rescheduled",
            title="Appointment Rescheduled",
            message=(
                f"Your appointment {old_appointment.appointment_code} has been rescheduled "
                f"to {new_appt.appointment_code} on {new_appt.appointment_date.isoformat()} "
                f"at {new_appt.start_time.strftime('%H:%M')}."
            ),
            hospital_id=new_appt.hospital_id,
            appointment_id=new_appt.id,
        )
        db.commit()

    return new_appt


def serialize_appointment(db: Session, appt: Appointment) -> dict:
    fee = float(appt.doctor.consultation_fee) if appt.doctor else None
    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == appt.doctor_id,
            DoctorHospital.hospital_id == appt.hospital_id,
        )
        .first()
    )
    if assoc and assoc.consultation_fee is not None:
        fee = float(assoc.consultation_fee)

    return {
        "id": appt.id,
        "appointment_code": appt.appointment_code,
        "patient_id": appt.patient_id,
        "patient_name": appt.patient.user.full_name if appt.patient and appt.patient.user else "",
        "patient_email": appt.patient.user.email if appt.patient and appt.patient.user else None,
        "patient_phone": appt.patient.user.phone if appt.patient and appt.patient.user else None,
        "doctor_id": appt.doctor_id,
        "doctor_name": appt.doctor.user.full_name if appt.doctor and appt.doctor.user else "",
        "doctor_specialization": appt.doctor.specialization if appt.doctor else None,
        "hospital_id": appt.hospital_id,
        "hospital_name": appt.hospital.name if appt.hospital else "",
        "department_id": appt.department_id,
        "department_name": appt.department.name if appt.department else None,
        "slot_id": appt.slot_id,
        "appointment_date": appt.appointment_date,
        "start_time": appt.start_time,
        "end_time": appt.end_time,
        "consultation_type": appt.consultation_type,
        "status": appt.status,
        "reason": appt.reason,
        "symptoms_summary": appt.symptoms_summary,
        "cancellation_reason": appt.cancellation_reason,
        "booked_at": appt.booked_at,
        "consultation_fee": fee,
        "queue_token_number": appt.queue_token.token_number if appt.queue_token else None,
        "queue_status": appt.queue_token.status if appt.queue_token else None,
        "has_prescription": appt.prescription is not None,
        "has_consultation_record": appt.consultation_record is not None,
    }
