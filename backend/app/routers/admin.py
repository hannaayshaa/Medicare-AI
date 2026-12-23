from datetime import datetime, timezone
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import UserRole, require_roles
from app.core.security import hash_password
from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.hospital import Hospital, HospitalAdmin
from app.models.medical_record import AuditLog
from app.models.notification import NotificationPreference
from app.models.patient import Patient
from app.models.user import User
from app.routers.doctors import serialize_doctor
from app.routers.hospitals import serialize_hospital
from app.routers.patients import serialize_patient
from app.schemas.hospital import HospitalAdminCreate, HospitalCreate, HospitalResponse, HospitalUpdate
from app.services.appointment_service import serialize_appointment
from app.utils.audit import write_audit_log

router = APIRouter(prefix="/api/admin", tags=["Platform Administration"])


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower().strip()).strip("-") or "hospital"


class UserStatusUpdate(BaseModel):
    is_active: bool


@router.get("/overview")
def api_platform_overview(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    return {
        "total_hospitals": db.query(Hospital).filter(Hospital.deleted_at.is_(None)).count(),
        "active_hospitals": db.query(Hospital)
        .filter(Hospital.deleted_at.is_(None), Hospital.status == "approved")
        .count(),
        "pending_hospital_approvals": db.query(Hospital)
        .filter(Hospital.deleted_at.is_(None), Hospital.status == "pending")
        .count(),
        "total_doctors": db.query(Doctor).filter(Doctor.deleted_at.is_(None)).count(),
        "total_patients": db.query(Patient).filter(Patient.deleted_at.is_(None)).count(),
        "total_appointments": db.query(Appointment).filter(Appointment.deleted_at.is_(None)).count(),
    }


@router.get("/hospitals", response_model=List[HospitalResponse])
def api_admin_list_hospitals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    q = db.query(Hospital).filter(Hospital.deleted_at.is_(None))
    if status_filter:
        q = q.filter(Hospital.status == status_filter)
    return [serialize_hospital(db, h) for h in q.order_by(Hospital.id.desc()).all()]


@router.post("/hospitals", response_model=HospitalResponse, status_code=status.HTTP_201_CREATED)
def api_admin_create_hospital(
    payload: HospitalCreate,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    base_slug = _slugify(payload.name)
    slug = base_slug
    idx = 1
    while db.query(Hospital).filter(Hospital.slug == slug).first():
        idx += 1
        slug = f"{base_slug}-{idx}"

    hosp = Hospital(
        name=payload.name.strip(),
        slug=slug,
        logo_url=payload.logo_url,
        image_url=payload.image_url,
        city=payload.city.strip(),
        state=payload.state,
        address=payload.address,
        phone=payload.phone,
        email=payload.email,
        website=payload.website,
        description=payload.description,
        facilities=payload.facilities or [],
        operating_hours=payload.operating_hours or {"mon_sat": "08:00 - 20:00", "emergency": "24/7"},
        status=payload.status or "approved",
        approved_by=current_user.id if (payload.status or "approved") == "approved" else None,
        approved_at=_utcnow() if (payload.status or "approved") == "approved" else None,
    )
    db.add(hosp)
    db.flush()
    write_audit_log(
        db,
        action="HOSPITAL_CREATED",
        resource_type="hospital",
        resource_id=str(hosp.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hosp.id,
    )
    db.commit()
    db.refresh(hosp)
    return serialize_hospital(db, hosp)


@router.put("/hospitals/{hospital_id}", response_model=HospitalResponse)
def api_admin_update_hospital(
    hospital_id: int,
    payload: HospitalUpdate,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    hosp = db.query(Hospital).filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)).first()
    if not hosp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(hosp, k, v)
    db.commit()
    db.refresh(hosp)
    return serialize_hospital(db, hosp)


@router.post("/hospitals/{hospital_id}/approve", response_model=HospitalResponse)
def api_admin_approve_hospital(
    hospital_id: int,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    hosp = db.query(Hospital).filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)).first()
    if not hosp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    hosp.status = "approved"
    hosp.approved_by = current_user.id
    hosp.approved_at = _utcnow()
    write_audit_log(
        db,
        action="HOSPITAL_APPROVED",
        resource_type="hospital",
        resource_id=str(hosp.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hosp.id,
    )
    db.commit()
    db.refresh(hosp)
    return serialize_hospital(db, hosp)


@router.post("/hospitals/{hospital_id}/suspend", response_model=HospitalResponse)
def api_admin_suspend_hospital(
    hospital_id: int,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    hosp = db.query(Hospital).filter(Hospital.id == hospital_id, Hospital.deleted_at.is_(None)).first()
    if not hosp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")
    hosp.status = "suspended"
    write_audit_log(
        db,
        action="HOSPITAL_SUSPENDED",
        resource_type="hospital",
        resource_id=str(hosp.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hosp.id,
    )
    db.commit()
    db.refresh(hosp)
    return serialize_hospital(db, hosp)


@router.post("/hospital-admins", status_code=status.HTTP_201_CREATED)
def api_create_hospital_admin(
    payload: HospitalAdminCreate,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered.")

    hosp = db.query(Hospital).filter(Hospital.id == payload.hospital_id, Hospital.deleted_at.is_(None)).first()
    if not hosp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hospital not found.")

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.HOSPITAL_ADMIN.value,
        full_name=payload.full_name.strip(),
        phone=payload.phone,
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()

    ha = HospitalAdmin(
        user_id=user.id,
        hospital_id=hosp.id,
        title=payload.title,
        is_primary=True,
    )
    db.add(ha)
    db.add(NotificationPreference(user_id=user.id))
    db.commit()
    return {
        "id": ha.id,
        "user_id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "hospital_id": hosp.id,
        "hospital_name": hosp.name,
        "title": ha.title,
    }


@router.get("/hospital-admins")
def api_list_hospital_admins(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    admins = db.query(HospitalAdmin).filter(HospitalAdmin.deleted_at.is_(None)).all()
    return [
        {
            "id": a.id,
            "user_id": a.user_id,
            "full_name": a.user.full_name if a.user else "",
            "email": a.user.email if a.user else "",
            "is_active": a.user.is_active if a.user else False,
            "hospital_id": a.hospital_id,
            "hospital_name": a.hospital.name if a.hospital else "",
            "title": a.title,
        }
        for a in admins
    ]


@router.get("/users")
def api_list_all_users(
    role: Optional[str] = Query(default=None),
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    q = db.query(User).filter(User.deleted_at.is_(None))
    if role:
        q = q.filter(User.role == role)
    users = q.order_by(User.id.desc()).limit(250).all()
    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "phone": u.phone,
            "role": u.role,
            "is_active": u.is_active,
            "is_verified": u.is_verified,
            "created_at": u.created_at,
        }
        for u in users
    ]


@router.patch("/users/{user_id}/status")
def api_toggle_user_status(
    user_id: int,
    payload: UserStatusUpdate,
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot deactivate your own platform administrator account.",
        )
    user = db.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    user.is_active = payload.is_active
    db.commit()
    return {"id": user.id, "is_active": user.is_active}


@router.get("/doctors")
def api_admin_list_doctors(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    docs = db.query(Doctor).filter(Doctor.deleted_at.is_(None)).all()
    return [serialize_doctor(db, d, include_unapproved_assocs=True) for d in docs]


@router.get("/patients")
def api_admin_list_patients(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    pats = db.query(Patient).filter(Patient.deleted_at.is_(None)).all()
    return [serialize_patient(p) for p in pats]


@router.get("/appointments")
def api_admin_list_appointments(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    appts = (
        db.query(Appointment)
        .filter(Appointment.deleted_at.is_(None))
        .order_by(Appointment.appointment_date.desc())
        .limit(250)
        .all()
    )
    return [serialize_appointment(db, a) for a in appts]


@router.get("/audit-logs")
def api_admin_audit_logs(
    limit: int = Query(default=150, ge=1, le=500),
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    user_ids = {l.actor_user_id for l in logs if l.actor_user_id}
    hosp_ids = {l.hospital_id for l in logs if l.hospital_id}
    users_map = {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()} if user_ids else {}
    hosps_map = {h.id: h for h in db.query(Hospital).filter(Hospital.id.in_(hosp_ids)).all()} if hosp_ids else {}

    return [
        {
            "id": l.id,
            "actor_user_id": l.actor_user_id,
            "actor_name": users_map[l.actor_user_id].full_name if l.actor_user_id in users_map else "System / Guest",
            "actor_email": users_map[l.actor_user_id].email if l.actor_user_id in users_map else None,
            "actor_role": l.actor_role,
            "hospital_id": l.hospital_id,
            "hospital_name": hosps_map[l.hospital_id].name if l.hospital_id in hosps_map else "Platform-Wide",
            "action": l.action,
            "resource_type": l.resource_type,
            "resource_id": l.resource_id,
            "details": l.details,
            "created_at": l.created_at,
        }
        for l in logs
    ]


@router.get("/settings")
def api_admin_system_settings(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN)),
):
    return {
        "app_name": settings.APP_NAME,
        "app_env": settings.APP_ENV,
        "ai_provider": settings.AI_PROVIDER,
        "ai_model": settings.AI_MODEL,
        "ollama_model": settings.OLLAMA_MODEL,
        "smtp_enabled": settings.SMTP_ENABLED,
        "reminder_scheduler_enabled": settings.REMINDER_SCHEDULER_ENABLED,
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
    }
