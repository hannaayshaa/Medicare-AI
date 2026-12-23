from datetime import date, datetime, time
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class DoctorHospitalInfo(BaseModel):
    hospital_id: int
    hospital_name: str
    hospital_city: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    consultation_fee: Optional[float] = None
    approval_status: str
    is_primary: bool


class DoctorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    full_name: str
    email: str
    phone: Optional[str] = None
    specialization: str
    qualifications: str
    experience_years: int
    license_number: Optional[str] = None
    bio: Optional[str] = None
    profile_image_url: Optional[str] = None
    consultation_fee: float
    approval_status: str
    hospitals: List[DoctorHospitalInfo] = []
    next_available_slot: Optional[str] = None


class DoctorProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = None
    specialization: Optional[str] = None
    qualifications: Optional[str] = None
    experience_years: Optional[int] = Field(default=None, ge=0, le=70)
    license_number: Optional[str] = None
    bio: Optional[str] = None
    profile_image_url: Optional[str] = None
    consultation_fee: Optional[float] = Field(default=None, ge=0)


class AdminCreateDoctorRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: str = Field(..., min_length=7, max_length=32)
    password: str = Field(..., min_length=8, max_length=128)
    specialization: str
    qualifications: str
    experience_years: int = Field(default=1, ge=0, le=70)
    department_id: int
    consultation_fee: float = Field(default=500.0, ge=0)
    license_number: Optional[str] = None
    bio: Optional[str] = None
    profile_image_url: Optional[str] = None
    auto_approve: bool = True


class AvailabilityCreate(BaseModel):
    hospital_id: int
    day_of_week: Optional[int] = Field(default=None, ge=0, le=6)
    specific_date: Optional[date] = None
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(default=30, ge=10, le=120)
    is_blocked: bool = False
    block_reason: Optional[str] = None
    consultation_type: str = Field(default="both")
    generate_days_ahead: int = Field(default=14, ge=1, le=60)


class AvailabilityResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    hospital_id: int
    hospital_name: Optional[str] = None
    day_of_week: Optional[int] = None
    specific_date: Optional[date] = None
    start_time: time
    end_time: time
    slot_duration_minutes: int
    is_blocked: bool
    block_reason: Optional[str] = None
    consultation_type: str
    is_active: bool


class SlotGenerateRequest(BaseModel):
    hospital_id: int
    start_date: date
    end_date: date
    start_time: time
    end_time: time
    slot_duration_minutes: int = Field(default=30, ge=10, le=120)
    consultation_type: str = "both"


class BlockDateRequest(BaseModel):
    hospital_id: int
    block_date: date
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    reason: Optional[str] = "Doctor unavailable"
