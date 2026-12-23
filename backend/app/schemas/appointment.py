from datetime import date, datetime, time
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class SlotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    hospital_id: int
    slot_date: date
    start_time: time
    end_time: time
    consultation_type: str
    is_booked: bool
    is_blocked: bool


class AppointmentCreate(BaseModel):
    hospital_id: int
    department_id: Optional[int] = None
    doctor_id: int
    slot_id: int
    consultation_type: str = Field(default="in_person", pattern="^(in_person|online)$")
    reason: Optional[str] = Field(default=None, max_length=1000)
    symptoms_summary: Optional[str] = Field(default=None, max_length=1000)


class AppointmentCancelRequest(BaseModel):
    cancellation_reason: Optional[str] = Field(default="Cancelled by user", max_length=500)


class AppointmentRescheduleRequest(BaseModel):
    new_slot_id: int
    reason: Optional[str] = Field(default=None, max_length=500)


class AppointmentStatusUpdate(BaseModel):
    status: str = Field(
        ...,
        pattern="^(pending|confirmed|cancelled|rescheduled|completed|rejected|no_show)$",
    )
    notes: Optional[str] = None


class AppointmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    appointment_code: str
    patient_id: int
    patient_name: str
    patient_email: Optional[str] = None
    patient_phone: Optional[str] = None
    doctor_id: int
    doctor_name: str
    doctor_specialization: Optional[str] = None
    hospital_id: int
    hospital_name: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    slot_id: Optional[int] = None
    appointment_date: date
    start_time: time
    end_time: time
    consultation_type: str
    status: str
    reason: Optional[str] = None
    symptoms_summary: Optional[str] = None
    cancellation_reason: Optional[str] = None
    booked_at: datetime
    consultation_fee: Optional[float] = None
    queue_token_number: Optional[str] = None
    queue_status: Optional[str] = None
    has_prescription: bool = False
    has_consultation_record: bool = False


class RecommendationRequest(BaseModel):
    department_name: Optional[str] = None
    department_id: Optional[int] = None
    hospital_id: Optional[int] = None
    preferred_date: Optional[date] = None
    preferred_time_window: Optional[str] = Field(
        default=None, pattern="^(morning|afternoon|evening|any)$"
    )
    consultation_type: str = Field(default="in_person", pattern="^(in_person|online|both)$")


class RecommendedDoctorSlot(BaseModel):
    doctor_id: int
    doctor_name: str
    specialization: str
    qualifications: str
    experience_years: int
    consultation_fee: float
    profile_image_url: Optional[str] = None
    hospital_id: int
    hospital_name: str
    hospital_city: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    earliest_slot: Optional[SlotResponse] = None
    alternative_slots: List[SlotResponse] = []
    match_score: float
    explanation: str
