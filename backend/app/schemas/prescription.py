from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class PrescriptionItemCreate(BaseModel):
    medicine_name: str = Field(..., min_length=1, max_length=150)
    dosage: str = Field(..., min_length=1, max_length=100)
    frequency: str = Field(..., min_length=1, max_length=100)
    duration: str = Field(..., min_length=1, max_length=100)
    instructions: Optional[str] = None


class PrescriptionCreate(BaseModel):
    appointment_id: int
    doctor_notes: Optional[str] = None
    valid_until: Optional[date] = None
    items: List[PrescriptionItemCreate] = Field(..., min_length=1)


class PrescriptionItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    medicine_name: str
    dosage: str
    frequency: str
    duration: str
    instructions: Optional[str] = None


class PrescriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    prescription_code: str
    appointment_id: int
    patient_id: int
    patient_name: str
    doctor_id: int
    doctor_name: str
    doctor_specialization: Optional[str] = None
    hospital_id: int
    hospital_name: str
    issued_date: date
    doctor_notes: Optional[str] = None
    valid_until: Optional[date] = None
    items: List[PrescriptionItemResponse] = []
    created_at: datetime


class ConsultationRecordCreate(BaseModel):
    appointment_id: int
    chief_complaint: Optional[str] = None
    clinical_notes: str = Field(..., min_length=3)
    vitals: Optional[Dict[str, Any]] = None
    diagnosis_summary: Optional[str] = None
    follow_up_date: Optional[date] = None
    follow_up_instructions: Optional[str] = None
    mark_completed: bool = True


class ConsultationRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    appointment_id: int
    appointment_code: Optional[str] = None
    patient_id: int
    patient_name: str
    doctor_id: int
    doctor_name: str
    hospital_id: int
    hospital_name: str
    chief_complaint: Optional[str] = None
    clinical_notes: str
    vitals: Optional[Dict[str, Any]] = None
    diagnosis_summary: Optional[str] = None
    follow_up_date: Optional[date] = None
    follow_up_instructions: Optional[str] = None
    created_at: datetime
