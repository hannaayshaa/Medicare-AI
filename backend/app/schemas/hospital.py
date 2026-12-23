from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class DepartmentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = None
    icon: Optional[str] = "stethoscope"
    consultation_fee_default: Optional[float] = Field(default=None, ge=0)
    is_active: bool = True


class DepartmentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = None
    icon: Optional[str] = None
    consultation_fee_default: Optional[float] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hospital_id: int
    name: str
    slug: str
    description: Optional[str] = None
    icon: Optional[str] = None
    consultation_fee_default: Optional[float] = None
    is_active: bool
    doctor_count: int = 0


class HospitalCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    logo_url: Optional[str] = None
    image_url: Optional[str] = None
    city: str = Field(..., min_length=2, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    address: str = Field(..., min_length=5)
    phone: str = Field(..., min_length=7, max_length=32)
    email: EmailStr
    website: Optional[str] = None
    description: Optional[str] = None
    facilities: Optional[List[str]] = None
    operating_hours: Optional[Dict[str, str]] = None
    status: Optional[str] = "approved"


class HospitalUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    logo_url: Optional[str] = None
    image_url: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    address: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[EmailStr] = None
    website: Optional[str] = None
    description: Optional[str] = None
    facilities: Optional[List[str]] = None
    operating_hours: Optional[Dict[str, str]] = None


class HospitalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    logo_url: Optional[str] = None
    image_url: Optional[str] = None
    city: str
    state: Optional[str] = None
    address: str
    phone: str
    email: str
    website: Optional[str] = None
    description: Optional[str] = None
    facilities: Optional[List[str]] = None
    operating_hours: Optional[Dict[str, str]] = None
    status: str
    departments: List[DepartmentResponse] = []
    doctor_count: int = 0
    created_at: Optional[datetime] = None


class HospitalAdminCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr
    phone: Optional[str] = None
    password: str = Field(..., min_length=8, max_length=128)
    hospital_id: int
    title: str = "Hospital Administrator"
