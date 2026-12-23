from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Doctor(Base):
    __tablename__ = "doctors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    specialization = Column(String(150), nullable=False, index=True)
    qualifications = Column(String(255), nullable=False)
    experience_years = Column(Integer, nullable=False, default=0)
    license_number = Column(String(80), nullable=True)
    bio = Column(Text, nullable=True)
    profile_image_url = Column(String(500), nullable=True)
    consultation_fee = Column(Numeric(10, 2), nullable=False, default=500.00)
    approval_status = Column(String(32), nullable=False, default="pending", index=True)  # pending | approved | rejected | suspended
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="doctor_profile", foreign_keys=[user_id])
    hospital_associations = relationship(
        "DoctorHospital", back_populates="doctor", cascade="all, delete-orphan"
    )
    availabilities = relationship(
        "DoctorAvailability", back_populates="doctor", cascade="all, delete-orphan"
    )
    slots = relationship(
        "AppointmentSlot", back_populates="doctor", cascade="all, delete-orphan"
    )
    appointments = relationship("Appointment", back_populates="doctor")


class DoctorHospital(Base):
    __tablename__ = "doctor_hospitals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = Column(Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True)
    consultation_fee = Column(Numeric(10, 2), nullable=True)
    approval_status = Column(String(32), nullable=False, default="pending", index=True)  # pending | approved | rejected
    is_primary = Column(Boolean, nullable=False, default=False)
    joined_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    doctor = relationship("Doctor", back_populates="hospital_associations")
    hospital = relationship("Hospital", back_populates="doctor_associations")
    department = relationship("Department", back_populates="doctor_associations")

    __table_args__ = (
        UniqueConstraint("doctor_id", "hospital_id", name="uq_doctor_hospital"),
        Index("ix_dh_hospital_status", "hospital_id", "approval_status"),
    )
