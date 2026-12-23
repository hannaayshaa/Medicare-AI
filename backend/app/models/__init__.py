from datetime import datetime, timezone

from app.core.database import Base
from app.models.user import User
from app.models.patient import Patient
from app.models.hospital import Hospital, HospitalAdmin
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.appointment import DoctorAvailability, AppointmentSlot, Appointment
from app.models.queue import QueueToken
from app.models.prescription import Prescription, PrescriptionItem
from app.models.medical_record import (
    ConsultationRecord,
    MedicalDocument,
    ChatbotConversation,
    ChatbotMessage,
    AuditLog,
)
from app.models.notification import Notification, NotificationPreference
from app.models.clinical_extras import (
    HospitalBed,
    Medicine,
    PharmacyOrder,
    PharmacyOrderItem,
    LabTest,
    LabBooking,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


__all__ = [
    "Base",
    "User",
    "Patient",
    "Hospital",
    "HospitalAdmin",
    "Department",
    "Doctor",
    "DoctorHospital",
    "DoctorAvailability",
    "AppointmentSlot",
    "Appointment",
    "QueueToken",
    "ConsultationRecord",
    "Prescription",
    "PrescriptionItem",
    "MedicalDocument",
    "Notification",
    "NotificationPreference",
    "ChatbotConversation",
    "ChatbotMessage",
    "AuditLog",
    "HospitalBed",
    "Medicine",
    "PharmacyOrder",
    "PharmacyOrderItem",
    "LabTest",
    "LabBooking",
]
