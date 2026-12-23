from datetime import datetime, timezone
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import UserRole, enforce_hospital_access, require_roles
from app.models.appointment import Appointment
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.models.user import User
from app.schemas.hospital import DepartmentCreate, DepartmentResponse, DepartmentUpdate

router = APIRouter(prefix="/api/departments", tags=["Departments"])


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower().strip()).strip("-") or "department"


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("", response_model=List[DepartmentResponse])
def list_departments(
    hospital_id: Optional[int] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = (
        db.query(Department)
        .join(Hospital, Department.hospital_id == Hospital.id)
        .filter(
            Department.deleted_at.is_(None),
            Department.is_active.is_(True),
            Hospital.deleted_at.is_(None),
            Hospital.status == "approved",
        )
    )
    if hospital_id:
        q = q.filter(Department.hospital_id == hospital_id)
    if search:
        q = q.filter(Department.name.ilike(f"%{search.strip()}%"))

    depts = q.order_by(Department.name.asc()).all()
    results = []
    for d in depts:
        doc_count = (
            db.query(DoctorHospital)
            .join(Doctor, DoctorHospital.doctor_id == Doctor.id)
            .filter(
                DoctorHospital.department_id == d.id,
                DoctorHospital.approval_status == "approved",
                DoctorHospital.deleted_at.is_(None),
                Doctor.approval_status == "approved",
                Doctor.deleted_at.is_(None),
            )
            .count()
        )
        results.append(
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
    return results


@router.get("/unique-names", response_model=List[str])
def list_unique_department_names(db: Session = Depends(get_db)):
    rows = (
        db.query(Department.name)
        .join(Hospital, Department.hospital_id == Hospital.id)
        .filter(
            Department.deleted_at.is_(None),
            Department.is_active.is_(True),
            Hospital.status == "approved",
            Hospital.deleted_at.is_(None),
        )
        .distinct()
        .order_by(Department.name.asc())
        .all()
    )
    return [r[0] for r in rows]


@router.post("/hospital/{hospital_id}", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(
    hospital_id: int,
    payload: DepartmentCreate,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, hospital_id)
    slug = _slugify(payload.name)
    exists = (
        db.query(Department)
        .filter(
            Department.hospital_id == hospital_id,
            Department.slug == slug,
            Department.deleted_at.is_(None),
        )
        .first()
    )
    if exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A department with this name already exists in this hospital.",
        )

    dept = Department(
        hospital_id=hospital_id,
        name=payload.name.strip(),
        slug=slug,
        description=payload.description,
        icon=payload.icon or "stethoscope",
        consultation_fee_default=payload.consultation_fee_default,
        is_active=payload.is_active,
    )
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return {
        "id": dept.id,
        "hospital_id": dept.hospital_id,
        "name": dept.name,
        "slug": dept.slug,
        "description": dept.description,
        "icon": dept.icon,
        "consultation_fee_default": float(dept.consultation_fee_default)
        if dept.consultation_fee_default is not None
        else None,
        "is_active": dept.is_active,
        "doctor_count": 0,
    }


@router.put("/{department_id}", response_model=DepartmentResponse)
def update_department(
    department_id: int,
    payload: DepartmentUpdate,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    dept = (
        db.query(Department)
        .filter(Department.id == department_id, Department.deleted_at.is_(None))
        .first()
    )
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    enforce_hospital_access(db, current_user, dept.hospital_id)

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(dept, k, v)
    if payload.name:
        dept.slug = _slugify(payload.name)

    db.commit()
    db.refresh(dept)
    return {
        "id": dept.id,
        "hospital_id": dept.hospital_id,
        "name": dept.name,
        "slug": dept.slug,
        "description": dept.description,
        "icon": dept.icon,
        "consultation_fee_default": float(dept.consultation_fee_default)
        if dept.consultation_fee_default is not None
        else None,
        "is_active": dept.is_active,
        "doctor_count": 0,
    }


@router.delete("/{department_id}")
def remove_department(
    department_id: int,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    dept = (
        db.query(Department)
        .filter(Department.id == department_id, Department.deleted_at.is_(None))
        .first()
    )
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found.")
    enforce_hospital_access(db, current_user, dept.hospital_id)

    active_appts = (
        db.query(Appointment)
        .filter(
            Appointment.department_id == dept.id,
            Appointment.status.in_(["pending", "confirmed"]),
            Appointment.deleted_at.is_(None),
        )
        .count()
    )
    if active_appts > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot remove department with upcoming confirmed or pending appointments.",
        )

    dept.deleted_at = _utcnow()
    dept.is_active = False
    db.commit()
    return {"message": "Department removed safely."}
