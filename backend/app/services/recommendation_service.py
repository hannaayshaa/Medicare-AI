from datetime import date, datetime, time, timezone
from typing import List

from sqlalchemy.orm import Session

from app.models.appointment import AppointmentSlot
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.schemas.appointment import RecommendationRequest


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _matches_time_window(slot_time: time, window: str | None) -> bool:
    if not window or window == "any":
        return True
    if window == "morning":
        return time(6, 0) <= slot_time < time(12, 0)
    if window == "afternoon":
        return time(12, 0) <= slot_time < time(17, 0)
    if window == "evening":
        return time(17, 0) <= slot_time <= time(22, 0)
    return True


def recommend_appointments(db: Session, req: RecommendationRequest) -> List[dict]:
    today = _utcnow().date()

    query = (
        db.query(DoctorHospital)
        .join(Doctor, DoctorHospital.doctor_id == Doctor.id)
        .join(Hospital, DoctorHospital.hospital_id == Hospital.id)
        .outerjoin(Department, DoctorHospital.department_id == Department.id)
        .filter(
            Doctor.approval_status == "approved",
            Doctor.deleted_at.is_(None),
            Hospital.status == "approved",
            Hospital.deleted_at.is_(None),
            DoctorHospital.approval_status == "approved",
            DoctorHospital.deleted_at.is_(None),
        )
    )

    if req.hospital_id:
        query = query.filter(DoctorHospital.hospital_id == req.hospital_id)

    if req.department_id:
        query = query.filter(DoctorHospital.department_id == req.department_id)
    elif req.department_name:
        term = f"%{req.department_name.strip().lower()}%"
        query = query.filter(
            (Department.name.ilike(term)) | (Doctor.specialization.ilike(term))
        )

    associations = query.all()
    recommendations = []

    for assoc in associations:
        doctor = assoc.doctor
        hospital = assoc.hospital
        dept = assoc.department

        slot_q = db.query(AppointmentSlot).filter(
            AppointmentSlot.doctor_id == doctor.id,
            AppointmentSlot.hospital_id == hospital.id,
            AppointmentSlot.is_booked.is_(False),
            AppointmentSlot.is_blocked.is_(False),
            AppointmentSlot.slot_date >= today,
        )

        if req.consultation_type != "both":
            slot_q = slot_q.filter(
                AppointmentSlot.consultation_type.in_(["both", req.consultation_type])
            )

        if req.preferred_date:
            preferred_slots = (
                slot_q.filter(AppointmentSlot.slot_date == req.preferred_date)
                .order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc())
                .all()
            )
        else:
            preferred_slots = (
                slot_q.order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc())
                .limit(20)
                .all()
            )

        # If preferred_date has no slots, fall back to upcoming slots so user sees alternatives
        fallback_used = False
        if not preferred_slots and req.preferred_date:
            fallback_used = True
            preferred_slots = (
                slot_q.order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc())
                .limit(10)
                .all()
            )

        window_filtered = [
            s for s in preferred_slots if _matches_time_window(s.start_time, req.preferred_time_window)
        ]
        candidate_slots = window_filtered if window_filtered else preferred_slots[:5]

        if not candidate_slots:
            continue

        earliest = candidate_slots[0]
        score = 50.0
        reasons = []

        if req.department_name or req.department_id:
            score += 20.0
            reasons.append(f"matches {dept.name if dept else doctor.specialization}")

        if req.hospital_id and hospital.id == req.hospital_id:
            score += 15.0
            reasons.append(f"at your preferred hospital ({hospital.name})")

        if req.preferred_date and earliest.slot_date == req.preferred_date:
            score += 15.0
            reasons.append(f"available on your preferred date ({req.preferred_date.isoformat()})")
        elif fallback_used:
            reasons.append(f"next earliest availability on {earliest.slot_date.isoformat()}")
        else:
            days_away = max(0, (earliest.slot_date - today).days)
            score += max(0, 10 - days_away)
            reasons.append(f"earliest slot on {earliest.slot_date.isoformat()} at {earliest.start_time.strftime('%H:%M')}")

        if req.preferred_time_window and req.preferred_time_window != "any":
            if window_filtered:
                score += 10.0
                reasons.append(f"{req.preferred_time_window} timing available")
            else:
                reasons.append("alternative time window offered")

        fee = float(assoc.consultation_fee if assoc.consultation_fee is not None else doctor.consultation_fee)
        explanation = "Recommended because this doctor " + ", ".join(reasons) + "."

        recommendations.append(
            {
                "doctor_id": doctor.id,
                "doctor_name": doctor.user.full_name if doctor.user else "Doctor",
                "specialization": doctor.specialization,
                "qualifications": doctor.qualifications,
                "experience_years": doctor.experience_years,
                "consultation_fee": fee,
                "profile_image_url": doctor.profile_image_url,
                "hospital_id": hospital.id,
                "hospital_name": hospital.name,
                "hospital_city": hospital.city,
                "department_id": dept.id if dept else None,
                "department_name": dept.name if dept else doctor.specialization,
                "earliest_slot": earliest,
                "alternative_slots": candidate_slots[1:5],
                "match_score": round(score, 1),
                "explanation": explanation,
            }
        )

    recommendations.sort(key=lambda r: (-r["match_score"], r["earliest_slot"].slot_date, r["earliest_slot"].start_time))
    return recommendations
