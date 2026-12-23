from collections import defaultdict
from datetime import datetime, timedelta, timezone
import time
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import UserRole
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_reset_token,
    hash_password,
    verify_password,
)
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital, HospitalAdmin
from app.models.notification import NotificationPreference
from app.models.patient import Patient
from app.models.user import User
from app.schemas.user import DoctorRegisterRequest, PatientRegisterRequest
from app.utils.audit import write_audit_log
from app.utils.email import send_email


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# In-memory login rate limiter (per email/IP key)
_LOGIN_ATTEMPTS: Dict[str, List[float]] = defaultdict(list)


def _check_rate_limit(key: str) -> None:
    now = time.time()
    window = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS
    max_attempts = settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
    _LOGIN_ATTEMPTS[key] = [t for t in _LOGIN_ATTEMPTS[key] if now - t < window]
    if len(_LOGIN_ATTEMPTS[key]) >= max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please wait a few minutes and try again.",
        )


def _record_failed_attempt(key: str) -> None:
    _LOGIN_ATTEMPTS[key].append(time.time())


def _clear_failed_attempts(key: str) -> None:
    _LOGIN_ATTEMPTS.pop(key, None)


def clear_rate_limit_cache() -> None:
    _LOGIN_ATTEMPTS.clear()


def register_patient(db: Session, payload: PatientRegisterRequest, ip: Optional[str] = None) -> dict:
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.PATIENT.value,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip(),
        is_active=True,
        is_verified=True,
    )
    db.add(user)
    db.flush()

    patient = Patient(
        user_id=user.id,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        address=payload.address,
        consent_accepted=payload.consent_accepted,
        consent_accepted_at=_utcnow() if payload.consent_accepted else None,
    )
    db.add(patient)
    db.flush()

    pref = NotificationPreference(user_id=user.id)
    db.add(pref)

    write_audit_log(
        db,
        action="PATIENT_REGISTERED",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        actor_role=user.role,
        ip_address=ip,
    )
    db.commit()
    db.refresh(user)
    db.refresh(patient)

    return _build_auth_payload(db, user)


def register_doctor(db: Session, payload: DoctorRegisterRequest, ip: Optional[str] = None) -> dict:
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    hospital = (
        db.query(Hospital)
        .filter(Hospital.id == payload.hospital_id, Hospital.deleted_at.is_(None))
        .first()
    )
    if not hospital:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected hospital was not found.",
        )

    if payload.department_id:
        dept = (
            db.query(Department)
            .filter(
                Department.id == payload.department_id,
                Department.hospital_id == hospital.id,
                Department.deleted_at.is_(None),
            )
            .first()
        )
        if not dept:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected department does not belong to this hospital.",
            )

    user = User(
        email=email,
        password_hash=hash_password(payload.password),
        role=UserRole.DOCTOR.value,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip(),
        is_active=True,
        is_verified=False,
    )
    db.add(user)
    db.flush()

    doctor = Doctor(
        user_id=user.id,
        specialization=payload.specialization.strip(),
        qualifications=payload.qualifications.strip(),
        experience_years=payload.experience_years,
        license_number=payload.license_number,
        bio=payload.bio or payload.availability_summary,
        profile_image_url=payload.profile_image_url,
        consultation_fee=payload.consultation_fee,
        approval_status="pending",
    )
    db.add(doctor)
    db.flush()

    assoc = DoctorHospital(
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        department_id=payload.department_id,
        consultation_fee=payload.consultation_fee,
        approval_status="pending",
        is_primary=True,
    )
    db.add(assoc)
    db.add(NotificationPreference(user_id=user.id))

    write_audit_log(
        db,
        action="DOCTOR_REGISTERED_PENDING",
        resource_type="doctor",
        resource_id=str(doctor.id),
        actor_user_id=user.id,
        actor_role=user.role,
        hospital_id=hospital.id,
        ip_address=ip,
    )
    db.commit()
    db.refresh(user)
    return _build_auth_payload(db, user)


def authenticate_user(
    db: Session, email: str, password: str, ip: Optional[str] = None
) -> dict:
    clean_email = email.lower().strip()
    rate_key = f"{clean_email}:{ip or 'local'}"
    _check_rate_limit(rate_key)

    user = (
        db.query(User)
        .filter(User.email == clean_email, User.deleted_at.is_(None))
        .first()
    )
    if not user or not verify_password(password, user.password_hash):
        _record_failed_attempt(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is inactive or suspended. Please contact support.",
        )

    _clear_failed_attempts(rate_key)
    write_audit_log(
        db,
        action="USER_LOGIN",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        actor_role=user.role,
        ip_address=ip,
    )
    db.commit()
    return _build_auth_payload(db, user)


def refresh_user_token(db: Session, refresh_token: str) -> dict:
    try:
        payload = decode_token(refresh_token)
        if payload.get("type") != "refresh":
            raise ValueError("Not a refresh token")
        user_id = int(payload.get("sub"))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    user = (
        db.query(User)
        .filter(User.id == user_id, User.deleted_at.is_(None), User.is_active.is_(True))
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )
    return _build_auth_payload(db, user)


def initiate_forgot_password(db: Session, email: str) -> Tuple[str, Optional[str]]:
    clean_email = email.lower().strip()
    user = db.query(User).filter(User.email == clean_email, User.deleted_at.is_(None)).first()
    if not user:
        return "If an account exists for this email, a reset token has been sent.", None

    token = generate_reset_token()
    user.reset_token = token
    user.reset_token_expires_at = _utcnow() + timedelta(minutes=30)
    db.commit()

    send_email(
        to_email=user.email,
        subject="MediCare AI - Password Reset Request",
        body_text=(
            f"Hello {user.full_name},\n\n"
            f"Use this password reset token within 30 minutes: {token}\n\n"
            f"If you did not request this, please ignore this email."
        ),
    )
    # In development mode, return token preview only when DEBUG=True so demo/testing works seamlessly
    dev_token = token if settings.DEBUG else None
    return "If an account exists for this email, a password reset link/token has been sent.", dev_token


def reset_password_with_token(db: Session, token: str, new_password: str) -> None:
    user = (
        db.query(User)
        .filter(User.reset_token == token, User.deleted_at.is_(None))
        .first()
    )
    if not user or not user.reset_token_expires_at or user.reset_token_expires_at < _utcnow():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )
    user.password_hash = hash_password(new_password)
    user.reset_token = None
    user.reset_token_expires_at = None
    write_audit_log(
        db,
        action="PASSWORD_RESET",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=user.id,
        actor_role=user.role,
    )
    db.commit()


def _build_auth_payload(db: Session, user: User) -> dict:
    hospital_id = None
    doctor_id = None
    patient_id = None

    if user.role == UserRole.HOSPITAL_ADMIN.value:
        ha = (
            db.query(HospitalAdmin)
            .filter(HospitalAdmin.user_id == user.id, HospitalAdmin.deleted_at.is_(None))
            .first()
        )
        if ha:
            hospital_id = ha.hospital_id
    elif user.role == UserRole.DOCTOR.value:
        doc = db.query(Doctor).filter(Doctor.user_id == user.id, Doctor.deleted_at.is_(None)).first()
        if doc:
            doctor_id = doc.id
    elif user.role == UserRole.PATIENT.value:
        pat = db.query(Patient).filter(Patient.user_id == user.id, Patient.deleted_at.is_(None)).first()
        if pat:
            patient_id = pat.id

    claims = {}
    if hospital_id is not None:
        claims["hospital_id"] = hospital_id
    if doctor_id is not None:
        claims["doctor_id"] = doctor_id
    if patient_id is not None:
        claims["patient_id"] = patient_id

    access_token = create_access_token(str(user.id), user.role, extra_claims=claims)
    refresh_token = create_refresh_token(str(user.id), user.role)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "user": user,
        "hospital_id": hospital_id,
        "doctor_id": doctor_id,
        "patient_id": patient_id,
    }
