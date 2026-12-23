from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Hospital(Base):
    __tablename__ = "hospitals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(200), nullable=False, index=True)
    slug = Column(String(220), nullable=False, unique=True, index=True)
    logo_url = Column(String(500), nullable=True)
    image_url = Column(String(500), nullable=True)
    city = Column(String(100), nullable=False, index=True)
    state = Column(String(100), nullable=True)
    address = Column(Text, nullable=False)
    phone = Column(String(32), nullable=False)
    emergency_phone = Column(String(32), nullable=True)
    has_emergency_dept = Column(Boolean, nullable=False, default=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    email = Column(String(255), nullable=False)
    website = Column(String(255), nullable=True)
    description = Column(Text, nullable=True)
    facilities = Column(JSON, nullable=True)
    operating_hours = Column(JSON, nullable=True)
    status = Column(String(32), nullable=False, default="approved", index=True)  # pending | approved | suspended
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    departments = relationship("Department", back_populates="hospital", cascade="all, delete-orphan")
    admins = relationship("HospitalAdmin", back_populates="hospital", cascade="all, delete-orphan")
    doctor_associations = relationship("DoctorHospital", back_populates="hospital")
    appointments = relationship("Appointment", back_populates="hospital")


class HospitalAdmin(Base):
    __tablename__ = "hospital_admins"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(100), nullable=False, default="Hospital Administrator")
    is_primary = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="hospital_admin_profile")
    hospital = relationship("Hospital", back_populates="admins")

    __table_args__ = (
        Index("ix_hospital_admins_hospital", "hospital_id", "deleted_at"),
    )
