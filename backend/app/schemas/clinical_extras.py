from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ReportExplainRequest(BaseModel):
    report_text: Optional[str] = Field(default=None, max_length=12000)
    document_id: Optional[int] = None


class ReportExplainResponse(BaseModel):
    summary: str
    key_terms: List[Dict[str, str]]
    questions_for_doctor: List[str]
    is_urgent_notice: bool = False
    provider_used: str
    disclaimer: str


class BedUpsertRequest(BaseModel):
    hospital_id: int
    department_id: Optional[int] = None
    ward_name: str = Field(..., min_length=2, max_length=120)
    bed_category: str = Field(..., pattern="^(general|icu)$")
    total_beds: int = Field(..., ge=0)
    available_beds: int = Field(..., ge=0)
    occupied_beds: int = Field(..., ge=0)
    reserved_beds: int = Field(default=0, ge=0)


class BedUpdateRequest(BaseModel):
    available_beds: int = Field(..., ge=0)
    occupied_beds: int = Field(..., ge=0)
    reserved_beds: int = Field(default=0, ge=0)
    total_beds: Optional[int] = Field(default=None, ge=0)


class MedicineCreateRequest(BaseModel):
    hospital_id: Optional[int] = None
    name: str = Field(..., min_length=2, max_length=160)
    generic_name: Optional[str] = None
    category: Optional[str] = None
    dosage_form: Optional[str] = None
    unit_price: float = Field(..., ge=0)
    stock_quantity: int = Field(..., ge=0)
    requires_prescription: bool = False


class PharmacyOrderItemInput(BaseModel):
    medicine_id: int
    quantity: int = Field(..., ge=1, le=50)


class PharmacyOrderCreateRequest(BaseModel):
    hospital_id: int
    prescription_id: Optional[int] = None
    delivery_address: str = Field(..., min_length=5)
    contact_phone: str = Field(..., min_length=7, max_length=32)
    notes: Optional[str] = None
    items: List[PharmacyOrderItemInput] = Field(..., min_length=1)


class PharmacyOrderStatusUpdate(BaseModel):
    status: str = Field(
        ...,
        pattern="^(pending|confirmed|preparing|dispatched|delivered|cancelled)$",
    )


class LabTestCreateRequest(BaseModel):
    hospital_id: Optional[int] = None
    name: str = Field(..., min_length=2, max_length=160)
    category: str = Field(default="Diagnostics", max_length=100)
    description: Optional[str] = None
    preparation_instructions: Optional[str] = None
    turnaround_hours: int = Field(default=24, ge=1, le=336)
    price: float = Field(..., ge=0)


class LabBookingCreateRequest(BaseModel):
    hospital_id: int
    lab_test_id: int
    appointment_date: date
    time_slot: str = Field(..., min_length=3, max_length=32)
    notes: Optional[str] = None


class LabBookingStatusUpdate(BaseModel):
    status: str = Field(
        ...,
        pattern="^(booked|sample_collected|processing|report_ready|cancelled)$",
    )
