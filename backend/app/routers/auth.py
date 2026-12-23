from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import get_current_user
from app.core.security import hash_password, verify_password
from app.models.user import User
from app.schemas.user import (
    AuthResponse,
    ChangePasswordRequest,
    DoctorRegisterRequest,
    ForgotPasswordRequest,
    LoginRequest,
    PatientRegisterRequest,
    ResetPasswordRequest,
    UserResponse,
)
from app.services.auth_service import (
    authenticate_user,
    initiate_forgot_password,
    refresh_user_token,
    register_doctor,
    register_patient,
    reset_password_with_token,
)
from app.utils.email import send_email

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


class RefreshRequest(BaseModel):
    refresh_token: str


class ContactMessageRequest(BaseModel):
    name: str
    email: EmailStr
    subject: str
    message: str


@router.post("/register/patient", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def api_register_patient(
    payload: PatientRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else None
    return register_patient(db, payload, ip=ip)


@router.post("/register/doctor", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def api_register_doctor(
    payload: DoctorRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else None
    return register_doctor(db, payload, ip=ip)


@router.post("/login", response_model=AuthResponse)
def api_login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = request.client.host if request.client else None
    return authenticate_user(db, payload.email, payload.password, ip=ip)


@router.post("/refresh", response_model=AuthResponse)
def api_refresh(payload: RefreshRequest, db: Session = Depends(get_db)):
    return refresh_user_token(db, payload.refresh_token)


@router.post("/logout")
def api_logout(current_user: User = Depends(get_current_user)):
    return {"message": "Logged out successfully."}


@router.post("/forgot-password")
def api_forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    msg, dev_token = initiate_forgot_password(db, payload.email)
    resp = {"message": msg}
    if dev_token:
        resp["dev_reset_token"] = dev_token
    return resp


@router.post("/reset-password")
def api_reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    reset_password_with_token(db, payload.token, payload.new_password)
    return {"message": "Your password has been reset successfully."}


@router.post("/change-password")
def api_change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password updated successfully."}


@router.get("/me", response_model=UserResponse)
def api_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/contact")
def api_contact_support(payload: ContactMessageRequest):
    send_email(
        to_email="support@medicare-ai.com",
        subject=f"[Contact Form] {payload.subject}",
        body_text=f"From: {payload.name} <{payload.email}>\n\n{payload.message}",
    )
    return {"message": "Thank you for contacting MediCare AI. Our support team will respond shortly."}
