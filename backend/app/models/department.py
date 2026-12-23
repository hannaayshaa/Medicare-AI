from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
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


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False, index=True)
    slug = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    icon = Column(String(64), nullable=True, default="stethoscope")
    consultation_fee_default = Column(Numeric(10, 2), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)
    deleted_at = Column(DateTime, nullable=True)

    hospital = relationship("Hospital", back_populates="departments")
    doctor_associations = relationship("DoctorHospital", back_populates="department")
    appointments = relationship("Appointment", back_populates="department")

    __table_args__ = (
        UniqueConstraint("hospital_id", "slug", name="uq_department_hospital_slug"),
    )
