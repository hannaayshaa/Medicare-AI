from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class QueueCheckInRequest(BaseModel):
    appointment_id: int


class QueueStatusUpdateRequest(BaseModel):
    status: str = Field(
        ...,
        pattern="^(waiting|called|in_consultation|completed|skipped|cancelled)$",
    )


class QueueTokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    token_number: str
    token_sequence: int
    hospital_id: int
    hospital_name: str
    doctor_id: int
    doctor_name: str
    appointment_id: int
    appointment_code: str
    patient_id: int
    patient_name: str
    queue_date: date
    status: str
    position: int
    estimated_wait_minutes: int
    wait_time_label: str = "Estimated wait time"
    currently_serving_token: Optional[str] = None
    called_at: Optional[datetime] = None
    consultation_started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    hospital_id: Optional[int] = None
    appointment_id: Optional[int] = None
    notification_type: str
    title: str
    message: str
    channel: str
    status: str
    scheduled_for: Optional[datetime] = None
    sent_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    created_at: datetime


class NotificationPreferenceUpdate(BaseModel):
    email_enabled: Optional[bool] = None
    in_app_enabled: Optional[bool] = None
    reminder_24h: Optional[bool] = None
    reminder_1h: Optional[bool] = None
    queue_updates: Optional[bool] = None
    prescription_alerts: Optional[bool] = None
    schedule_changes: Optional[bool] = None


class NotificationPreferenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    email_enabled: bool
    in_app_enabled: bool
    reminder_24h: bool
    reminder_1h: bool
    queue_updates: bool
    prescription_alerts: bool
    schedule_changes: bool


class MedicalDocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    appointment_id: Optional[int] = None
    hospital_id: Optional[int] = None
    document_type: str
    title: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    notes: Optional[str] = None
    created_at: datetime


class ChatbotQueryRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    hospital_id: Optional[int] = None


class ChatbotMessageResponse(BaseModel):
    session_id: str
    reply: str
    provider_used: str
    is_emergency: bool = False
    suggested_departments: List[str] = []
    doctors: List[Dict[str, Any]] = []
    hospitals: List[Dict[str, Any]] = []
    disclaimer: str
    created_at: datetime
