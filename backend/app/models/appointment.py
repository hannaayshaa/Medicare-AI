from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DoctorAvailability(Base):
    __tablename__ = "doctor_availability"

    id = Column(Integer, primary_key=True, autoincrement=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    day_of_week = Column(Integer, nullable=True)  # 0=Mon .. 6=Sun (null if specific_date block)
    specific_date = Column(Date, nullable=True, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    slot_duration_minutes = Column(Integer, nullable=False, default=30)
    is_blocked = Column(Boolean, nullable=False, default=False)
    block_reason = Column(String(255), nullable=True)
    consultation_type = Column(String(20), nullable=False, default="both")  # in_person | online | both
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    doctor = relationship("Doctor", back_populates="availabilities")
    hospital = relationship("Hospital")


class AppointmentSlot(Base):
    __tablename__ = "appointment_slots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    availability_id = Column(
        Integer, ForeignKey("doctor_availability.id", ondelete="SET NULL"), nullable=True
    )
    slot_date = Column(Date, nullable=False, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    consultation_type = Column(String(20), nullable=False, default="both")
    is_booked = Column(Boolean, nullable=False, default=False, index=True)
    is_blocked = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    doctor = relationship("Doctor", back_populates="slots")
    hospital = relationship("Hospital")
    appointment = relationship("Appointment", back_populates="slot", uselist=False)

    __table_args__ = (
        UniqueConstraint(
            "doctor_id", "hospital_id", "slot_date", "start_time", name="uq_doctor_hospital_slot"
        ),
        Index("ix_slots_lookup", "doctor_id", "hospital_id", "slot_date", "is_booked"),
    )


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    appointment_code = Column(String(32), nullable=False, unique=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    slot_id = Column(Integer, ForeignKey("appointment_slots.id", ondelete="SET NULL"), nullable=True)

    appointment_date = Column(Date, nullable=False, index=True)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    consultation_type = Column(String(20), nullable=False, default="in_person")  # in_person | online
    status = Column(
        String(24), nullable=False, default="confirmed", index=True
    )  # pending | confirmed | cancelled | rescheduled | completed | rejected | no_show

    reason = Column(Text, nullable=True)
    symptoms_summary = Column(Text, nullable=True)
    cancellation_reason = Column(Text, nullable=True)
    cancelled_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    booked_at = Column(DateTime, nullable=False, default=_utcnow)
    confirmed_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    rescheduled_from_id = Column(Integer, ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)

    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    patient = relationship("Patient", back_populates="appointments")
    doctor = relationship("Doctor", back_populates="appointments")
    hospital = relationship("Hospital", back_populates="appointments")
    department = relationship("Department", back_populates="appointments")
    slot = relationship("AppointmentSlot", back_populates="appointment")
    queue_token = relationship("QueueToken", back_populates="appointment", uselist=False)
    consultation_record = relationship("ConsultationRecord", back_populates="appointment", uselist=False)
    prescription = relationship("Prescription", back_populates="appointment", uselist=False)

    __table_args__ = (
        Index("ix_appt_hospital_date", "hospital_id", "appointment_date", "status"),
        Index("ix_appt_doctor_date", "doctor_id", "appointment_date", "status"),
    )
