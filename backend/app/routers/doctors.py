from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    UserRole,
    enforce_hospital_access,
    get_hospital_admin_hospital_id,
    require_roles,
)
from app.core.security import hash_password
from app.models.appointment import AppointmentSlot, DoctorAvailability
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.models.notification import NotificationPreference
from app.models.user import User
from app.schemas.appointment import SlotResponse
from app.schemas.doctor import (
    AdminCreateDoctorRequest,
    AvailabilityCreate,
    AvailabilityResponse,
    BlockDateRequest,
    DoctorProfileUpdate,
    DoctorResponse,
    SlotGenerateRequest,
)
from app.services.appointment_service import (
    block_doctor_date,
    create_doctor_availability,
    generate_slots_custom,
)
from app.utils.audit import write_audit_log

router = APIRouter(prefix="/api/doctors", tags=["Doctors"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def serialize_doctor(
    db: Session, doc: Doctor, include_unapproved_assocs: bool = False
) -> dict:
    today = _utcnow().date()
    assocs = []
    for a in doc.hospital_associations:
        if a.deleted_at is not None:
            continue
        if not include_unapproved_assocs and a.approval_status != "approved":
            continue
        if a.hospital and a.hospital.deleted_at is None:
            assocs.append(
                {
                    "hospital_id": a.hospital_id,
                    "hospital_name": a.hospital.name,
                    "hospital_city": a.hospital.city,
                    "department_id": a.department_id,
                    "department_name": a.department.name if a.department else None,
                    "consultation_fee": float(a.consultation_fee)
                    if a.consultation_fee is not None
                    else float(doc.consultation_fee),
                    "approval_status": a.approval_status,
                    "is_primary": a.is_primary,
                }
            )

    next_slot = (
        db.query(AppointmentSlot)
        .filter(
            AppointmentSlot.doctor_id == doc.id,
            AppointmentSlot.slot_date >= today,
            AppointmentSlot.is_booked.is_(False),
            AppointmentSlot.is_blocked.is_(False),
        )
        .order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc())
        .first()
    )
    next_str = (
        f"{next_slot.slot_date.isoformat()} {next_slot.start_time.strftime('%H:%M')}"
        if next_slot
        else None
    )

    return {
        "id": doc.id,
        "user_id": doc.user_id,
        "full_name": doc.user.full_name if doc.user else "",
        "email": doc.user.email if doc.user else "",
        "phone": doc.user.phone if doc.user else None,
        "specialization": doc.specialization,
        "qualifications": doc.qualifications,
        "experience_years": doc.experience_years,
        "license_number": doc.license_number,
        "bio": doc.bio,
        "profile_image_url": doc.profile_image_url,
        "consultation_fee": float(doc.consultation_fee),
        "approval_status": doc.approval_status,
        "hospitals": assocs,
        "next_available_slot": next_str,
    }


@router.get("", response_model=List[DoctorResponse])
def list_public_doctors(
    search: Optional[str] = Query(default=None),
    hospital_id: Optional[int] = Query(default=None),
    department_id: Optional[int] = Query(default=None),
    department_name: Optional[str] = Query(default=None),
    specialization: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    available_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Doctor)
        .join(User, Doctor.user_id == User.id)
        .filter(
            Doctor.deleted_at.is_(None),
            Doctor.approval_status == "approved",
            User.is_active.is_(True),
        )
    )
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            (User.full_name.ilike(term))
            | (Doctor.specialization.ilike(term))
            | (Doctor.qualifications.ilike(term))
        )
    if specialization:
        q = q.filter(Doctor.specialization.ilike(f"%{specialization.strip()}%"))

    doctors = q.order_by(Doctor.experience_years.desc()).all()
    out = []
    for d in doctors:
        item = serialize_doctor(db, d)
        if not item["hospitals"]:
            continue
        if hospital_id and not any(h["hospital_id"] == hospital_id for h in item["hospitals"]):
            continue
        if department_id and not any(h["department_id"] == department_id for h in item["hospitals"]):
            continue
        if department_name:
            dn = department_name.strip().lower()
            if not any(
                (h["department_name"] or "").lower().find(dn) != -1 for h in item["hospitals"]
            ) and dn not in item["specialization"].lower():
                continue
        if city:
            c_lower = city.strip().lower()
            if not any(c_lower in h["hospital_city"].lower() for h in item["hospitals"]):
                continue
        if available_only and not item["next_available_slot"]:
            continue
        out.append(item)
    return out


@router.get("/me/profile", response_model=DoctorResponse)
def get_my_doctor_profile(
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    return serialize_doctor(db, doc, include_unapproved_assocs=True)


@router.put("/me/profile", response_model=DoctorResponse)
def update_my_doctor_profile(
    payload: DoctorProfileUpdate,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    data = payload.model_dump(exclude_unset=True)
    if "full_name" in data:
        current_user.full_name = data.pop("full_name")
    if "phone" in data:
        current_user.phone = data.pop("phone")
    for k, v in data.items():
        setattr(doc, k, v)
    db.commit()
    db.refresh(doc)
    return serialize_doctor(db, doc, include_unapproved_assocs=True)


@router.get("/me/availability", response_model=List[AvailabilityResponse])
def get_my_availability(
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    rows = (
        db.query(DoctorAvailability)
        .filter(DoctorAvailability.doctor_id == doc.id, DoctorAvailability.is_active.is_(True))
        .order_by(DoctorAvailability.id.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "doctor_id": r.doctor_id,
            "hospital_id": r.hospital_id,
            "hospital_name": r.hospital.name if r.hospital else None,
            "day_of_week": r.day_of_week,
            "specific_date": r.specific_date,
            "start_time": r.start_time,
            "end_time": r.end_time,
            "slot_duration_minutes": r.slot_duration_minutes,
            "is_blocked": r.is_blocked,
            "block_reason": r.block_reason,
            "consultation_type": r.consultation_type,
            "is_active": r.is_active,
        }
        for r in rows
    ]


@router.post("/me/availability", response_model=AvailabilityResponse, status_code=status.HTTP_201_CREATED)
def add_my_availability(
    payload: AvailabilityCreate,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    avail = create_doctor_availability(db, doc.id, payload)
    return {
        "id": avail.id,
        "doctor_id": avail.doctor_id,
        "hospital_id": avail.hospital_id,
        "hospital_name": avail.hospital.name if avail.hospital else None,
        "day_of_week": avail.day_of_week,
        "specific_date": avail.specific_date,
        "start_time": avail.start_time,
        "end_time": avail.end_time,
        "slot_duration_minutes": avail.slot_duration_minutes,
        "is_blocked": avail.is_blocked,
        "block_reason": avail.block_reason,
        "consultation_type": avail.consultation_type,
        "is_active": avail.is_active,
    }


@router.post("/me/slots/generate")
def doctor_generate_slots(
    payload: SlotGenerateRequest,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    created = generate_slots_custom(db, doc.id, payload)
    return {"created_slots": created, "message": f"Generated {created} appointment slots."}


@router.post("/me/block-date")
def doctor_block_date(
    payload: BlockDateRequest,
    current_user: User = Depends(require_roles(UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    doc = db.query(Doctor).filter(Doctor.user_id == current_user.id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile not found.")
    blocked = block_doctor_date(db, doc.id, payload)
    return {"blocked_slots": blocked, "message": "Date blocked successfully."}


@router.get("/hospital/{hospital_id}/manage", response_model=List[DoctorResponse])
def hospital_admin_list_doctors(
    hospital_id: int,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    assocs = (
        db.query(DoctorHospital)
        .filter(DoctorHospital.hospital_id == hospital_id, DoctorHospital.deleted_at.is_(None))
        .all()
    )
    return [serialize_doctor(db, a.doctor, include_unapproved_assocs=True) for a in assocs if a.doctor]


@router.post("/hospital/{hospital_id}/create", response_model=DoctorResponse, status_code=status.HTTP_201_CREATED)
def hospital_admin_create_doctor(
    hospital_id: int,
    payload: AdminCreateDoctorRequest,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered.")

    dept = (
        db.query(Department)
        .filter(Department.id == payload.department_id, Department.hospital_id == hospital_id)
        .first()
    )
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found in hospital.")

    status_val = "approved" if payload.auto_approve else "pending"
    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.DOCTOR.value,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip(),
        is_active=True,
        is_verified=payload.auto_approve,
    )
    db.add(user)
    db.flush()

    doc = Doctor(
        user_id=user.id,
        specialization=payload.specialization,
        qualifications=payload.qualifications,
        experience_years=payload.experience_years,
        license_number=payload.license_number,
        bio=payload.bio,
        profile_image_url=payload.profile_image_url,
        consultation_fee=payload.consultation_fee,
        approval_status=status_val,
        approved_by=current_user.id if payload.auto_approve else None,
        approved_at=_utcnow() if payload.auto_approve else None,
    )
    db.add(doc)
    db.flush()

    db.add(
        DoctorHospital(
            doctor_id=doc.id,
            hospital_id=hospital_id,
            department_id=dept.id,
            consultation_fee=payload.consultation_fee,
            approval_status=status_val,
            is_primary=True,
            joined_at=_utcnow() if payload.auto_approve else None,
        )
    )
    db.add(NotificationPreference(user_id=user.id))
    write_audit_log(
        db,
        action="DOCTOR_CREATED_BY_ADMIN",
        resource_type="doctor",
        resource_id=str(doc.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hospital_id,
    )
    db.commit()
    db.refresh(doc)
    return serialize_doctor(db, doc, include_unapproved_assocs=True)


@router.post("/{doctor_id}/hospital/{hospital_id}/approve", response_model=DoctorResponse)
def approve_doctor_for_hospital(
    doctor_id: int,
    hospital_id: int,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == doctor_id,
            DoctorHospital.hospital_id == hospital_id,
            DoctorHospital.deleted_at.is_(None),
        )
        .first()
    )
    if not assoc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor affiliation not found.")

    now = _utcnow()
    assoc.approval_status = "approved"
    assoc.joined_at = now
    doc = assoc.doctor
    doc.approval_status = "approved"
    doc.approved_by = current_user.id
    doc.approved_at = now
    if doc.user:
        doc.user.is_verified = True

    write_audit_log(
        db,
        action="DOCTOR_APPROVED",
        resource_type="doctor",
        resource_id=str(doc.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hospital_id,
    )
    db.commit()
    db.refresh(doc)
    return serialize_doctor(db, doc, include_unapproved_assocs=True)


@router.post("/{doctor_id}/hospital/{hospital_id}/reject", response_model=DoctorResponse)
def reject_doctor_for_hospital(
    doctor_id: int,
    hospital_id: int,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    assoc = (
        db.query(DoctorHospital)
        .filter(
            DoctorHospital.doctor_id == doctor_id,
            DoctorHospital.hospital_id == hospital_id,
            DoctorHospital.deleted_at.is_(None),
        )
        .first()
    )
    if not assoc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor affiliation not found.")

    assoc.approval_status = "rejected"
    doc = assoc.doctor
    doc.approval_status = "rejected"
    db.commit()
    db.refresh(doc)
    return serialize_doctor(db, doc, include_unapproved_assocs=True)


@router.get("/{doctor_id}/slots", response_model=List[SlotResponse])
def get_doctor_available_slots(
    doctor_id: int,
    hospital_id: int = Query(...),
    slot_date: Optional[date] = Query(default=None),
    consultation_type: Optional[str] = Query(default=None),
    include_booked: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    today = _utcnow().date()
    q = db.query(AppointmentSlot).filter(
        AppointmentSlot.doctor_id == doctor_id,
        AppointmentSlot.hospital_id == hospital_id,
        AppointmentSlot.is_blocked.is_(False),
    )
    if slot_date:
        q = q.filter(AppointmentSlot.slot_date == slot_date)
    else:
        q = q.filter(AppointmentSlot.slot_date >= today)

    if not include_booked:
        q = q.filter(AppointmentSlot.is_booked.is_(False))

    if consultation_type and consultation_type != "both":
        q = q.filter(AppointmentSlot.consultation_type.in_(["both", consultation_type]))

    return q.order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc()).all()


@router.get("/{doctor_id}", response_model=DoctorResponse)
def get_doctor_details(doctor_id: int, db: Session = Depends(get_db)):
    doc = (
        db.query(Doctor)
        .filter(
            Doctor.id == doctor_id,
            Doctor.deleted_at.is_(None),
            Doctor.approval_status == "approved",
        )
        .first()
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor not found.")
    return serialize_doctor(db, doc)
