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
from app.models.appointment import AppointmentSlot
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.models.medical_record import AuditLog
from app.models.user import User
from app.schemas.hospital import HospitalResponse, HospitalUpdate
from app.utils.audit import write_audit_log

router = APIRouter(prefix="/api/hospitals", tags=["Hospitals"])


def _utcnow_date() -> date:
    return datetime.now(timezone.utc).date()


def serialize_hospital(db: Session, h: Hospital) -> dict:
    depts = (
        db.query(Department)
        .filter(
            Department.hospital_id == h.id,
            Department.deleted_at.is_(None),
            Department.is_active.is_(True),
        )
        .order_by(Department.name.asc())
        .all()
    )
    dept_list = []
    for d in depts:
        doc_count = (
            db.query(DoctorHospital)
            .join(Doctor, DoctorHospital.doctor_id == Doctor.id)
            .filter(
                DoctorHospital.hospital_id == h.id,
                DoctorHospital.department_id == d.id,
                DoctorHospital.approval_status == "approved",
                DoctorHospital.deleted_at.is_(None),
                Doctor.approval_status == "approved",
                Doctor.deleted_at.is_(None),
            )
            .count()
        )
        dept_list.append(
            {
                "id": d.id,
                "hospital_id": d.hospital_id,
                "name": d.name,
                "slug": d.slug,
                "description": d.description,
                "icon": d.icon,
                "consultation_fee_default": float(d.consultation_fee_default)
                if d.consultation_fee_default is not None
                else None,
                "is_active": d.is_active,
                "doctor_count": doc_count,
            }
        )

    total_docs = (
        db.query(DoctorHospital)
        .join(Doctor, DoctorHospital.doctor_id == Doctor.id)
        .filter(
            DoctorHospital.hospital_id == h.id,
            DoctorHospital.approval_status == "approved",
            DoctorHospital.deleted_at.is_(None),
            Doctor.approval_status == "approved",
            Doctor.deleted_at.is_(None),
        )
        .count()
    )

    return {
        "id": h.id,
        "name": h.name,
        "slug": h.slug,
        "logo_url": h.logo_url,
        "image_url": h.image_url,
        "city": h.city,
        "state": h.state,
        "address": h.address,
        "phone": h.phone,
        "email": h.email,
        "website": h.website,
        "description": h.description,
        "facilities": h.facilities or [],
        "operating_hours": h.operating_hours or {},
        "status": h.status,
        "departments": dept_list,
        "doctor_count": total_docs,
        "created_at": h.created_at,
    }


@router.get("", response_model=List[HospitalResponse])
def list_hospitals(
    search: Optional[str] = Query(default=None),
    city: Optional[str] = Query(default=None),
    department: Optional[str] = Query(default=None),
    available_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    q = db.query(Hospital).filter(
        Hospital.deleted_at.is_(None),
        Hospital.status == "approved",
    )
    if search:
        term = f"%{search.strip()}%"
        q = q.filter(
            (Hospital.name.ilike(term))
            | (Hospital.city.ilike(term))
            | (Hospital.address.ilike(term))
        )
    if city:
        q = q.filter(Hospital.city.ilike(f"%{city.strip()}%"))

    hospitals = q.order_by(Hospital.name.asc()).all()
    results = []
    today = _utcnow_date()

    for h in hospitals:
        item = serialize_hospital(db, h)
        if department:
            d_term = department.strip().lower()
            if not any(d_term in d["name"].lower() for d in item["departments"]):
                continue
        if available_only:
            has_open_slot = (
                db.query(AppointmentSlot)
                .filter(
                    AppointmentSlot.hospital_id == h.id,
                    AppointmentSlot.slot_date >= today,
                    AppointmentSlot.is_booked.is_(False),
                    AppointmentSlot.is_blocked.is_(False),
                )
                .first()
            )
            if not has_open_slot:
                continue
        results.append(item)
    return results


@router.get("/locations", response_model=List[str])
def list_hospital_locations(db: Session = Depends(get_db)):
    rows = (
        db.query(Hospital.city)
        .filter(Hospital.deleted_at.is_(None), Hospital.status == "approved")
        .distinct()
        .order_by(Hospital.city.asc())
        .all()
    )
    return [r[0] for r in rows if r[0]]


@router.get("/my-hospital", response_model=HospitalResponse)
def get_my_hospital(
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    hospital_id = get_hospital_admin_hospital_id(db, current_user)
    h = db.query(Hospital).filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)).first()
    if not h:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    return serialize_hospital(db, h)


@router.get("/my-hospital/activity")
def get_my_hospital_activity(
    limit: int = Query(default=100, ge=1, le=300),
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    hospital_id = get_hospital_admin_hospital_id(db, current_user)
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.hospital_id == hospital_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )
    user_ids = {l.actor_user_id for l in logs if l.actor_user_id}
    users_map = {
        u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()
    } if user_ids else {}

    return [
        {
            "id": l.id,
            "actor_user_id": l.actor_user_id,
            "actor_name": users_map[l.actor_user_id].full_name if l.actor_user_id in users_map else "System / Guest",
            "actor_email": users_map[l.actor_user_id].email if l.actor_user_id in users_map else None,
            "actor_role": l.actor_role or (users_map[l.actor_user_id].role if l.actor_user_id in users_map else "system"),
            "hospital_id": l.hospital_id,
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "created_at": l.created_at,
        }
        for l in logs
    ]


@router.get("/{hospital_id}", response_model=HospitalResponse)
def get_hospital_details(hospital_id: int, db: Session = Depends(get_db)):
    h = (
        db.query(Hospital)
        .filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None))
        .first()
    )
    if not h or h.status != "approved":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    return serialize_hospital(db, h)


@router.put("/{hospital_id}", response_model=HospitalResponse)
def update_hospital_profile(
    hospital_id: int,
    payload: HospitalUpdate,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    h = db.query(Hospital).filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)).first()
    if not h:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(h, field, value)

    write_audit_log(
        db,
        action="HOSPITAL_UPDATED",
        resource_type="hospital",
        resource_id=str(h.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=h.id,
    )
    db.commit()
    db.refresh(h)
    return serialize_hospital(db, h)
