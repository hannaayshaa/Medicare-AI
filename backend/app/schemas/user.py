from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class PatientRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=7, max_length=32)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(default=None, max_length=32)
    address: Optional[str] = None
    password: str = Field(..., min_length=8, max_length=128)
    consent_accepted: bool = True


class DoctorRegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=7, max_length=32)
    specialization: str = Field(..., min_length=2, max_length=150)
    qualifications: str = Field(..., min_length=2, max_length=255)
    experience_years: int = Field(default=0, ge=0, le=70)
    hospital_id: int
    department_id: Optional[int] = None
    consultation_fee: float = Field(default=500.0, ge=0, le=100000)
    license_number: Optional[str] = Field(default=None, max_length=80)
    bio: Optional[str] = None
    profile_image_url: Optional[str] = None
    availability_summary: Optional[str] = None
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str
    full_name: str
    phone: Optional[str] = None
    is_active: bool
    is_verified: bool
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse
    hospital_id: Optional[int] = None
    doctor_id: Optional[int] = None
    patient_id: Optional[int] = None
