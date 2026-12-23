from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class QueueToken(Base):
    __tablename__ = "queue_tokens"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token_number = Column(String(32), nullable=False, index=True)
    token_sequence = Column(Integer, nullable=False)
    hospital_id = Column(Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id = Column(Integer, ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    appointment_id = Column(
        Integer, ForeignKey("appointments.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    patient_id = Column(Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    queue_date = Column(Date, nullable=False, index=True)
    status = Column(
        String(24), nullable=False, default="waiting", index=True
    )  # waiting | called | in_consultation | completed | skipped | cancelled
    position = Column(Integer, nullable=False, default=1)
    estimated_wait_minutes = Column(Integer, nullable=False, default=15)
    called_at = Column(DateTime, nullable=True)
    consultation_started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    appointment = relationship("Appointment", back_populates="queue_token")
    hospital = relationship("Hospital")
    doctor = relationship("Doctor")
    patient = relationship("Patient")

    __table_args__ = (
        UniqueConstraint(
            "hospital_id", "doctor_id", "queue_date", "token_sequence",
            name="uq_queue_doctor_date_seq",
        ),
        Index("ix_queue_active", "hospital_id", "doctor_id", "queue_date", "status"),
    )
