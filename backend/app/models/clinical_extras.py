from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class HospitalBed(Base):
    __tablename__ = "hospital_beds"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hospital_id = Column(
        Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    department_id = Column(
        Integer, ForeignKey("departments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    ward_name = Column(String(120), nullable=False)
    bed_category = Column(String(20), nullable=False, default="general")  # general | icu
    total_beds = Column(Integer, nullable=False, default=0)
    available_beds = Column(Integer, nullable=False, default=0)
    occupied_beds = Column(Integer, nullable=False, default=0)
    reserved_beds = Column(Integer, nullable=False, default=0)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    hospital = relationship("Hospital")
    department = relationship("Department")


class Medicine(Base):
    __tablename__ = "medicines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hospital_id = Column(
        Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(160), nullable=False, index=True)
    generic_name = Column(String(160), nullable=True)
    category = Column(String(100), nullable=True)
    dosage_form = Column(String(80), nullable=True)
    unit_price = Column(Numeric(10, 2), nullable=False, default=50.00)
    stock_quantity = Column(Integer, nullable=False, default=0)
    requires_prescription = Column(Boolean, nullable=False, default=False)
    is_available = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    hospital = relationship("Hospital")


class PharmacyOrder(Base):
    __tablename__ = "pharmacy_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_code = Column(String(32), nullable=False, unique=True, index=True)
    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hospital_id = Column(
        Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    prescription_id = Column(
        Integer, ForeignKey("prescriptions.id", ondelete="SET NULL"), nullable=True
    )
    delivery_address = Column(Text, nullable=False)
    contact_phone = Column(String(32), nullable=False)
    total_amount = Column(Numeric(10, 2), nullable=False, default=0)
    status = Column(
        String(32), nullable=False, default="pending", index=True
    )  # pending | confirmed | preparing | dispatched | delivered | cancelled
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    patient = relationship("Patient")
    hospital = relationship("Hospital")
    prescription = relationship("Prescription")
    items = relationship(
        "PharmacyOrderItem", back_populates="order", cascade="all, delete-orphan"
    )


class PharmacyOrderItem(Base):
    __tablename__ = "pharmacy_order_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(
        Integer, ForeignKey("pharmacy_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id = Column(
        Integer, ForeignKey("medicines.id", ondelete="SET NULL"), nullable=True
    )
    medicine_name = Column(String(160), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    unit_price = Column(Numeric(10, 2), nullable=False, default=0)
    subtotal = Column(Numeric(10, 2), nullable=False, default=0)

    order = relationship("PharmacyOrder", back_populates="items")


class LabTest(Base):
    __tablename__ = "lab_tests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    hospital_id = Column(
        Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(160), nullable=False, index=True)
    category = Column(String(100), nullable=False, default="Diagnostics")
    description = Column(Text, nullable=True)
    preparation_instructions = Column(Text, nullable=True)
    turnaround_hours = Column(Integer, nullable=False, default=24)
    price = Column(Numeric(10, 2), nullable=False, default=500.00)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)

    hospital = relationship("Hospital")


class LabBooking(Base):
    __tablename__ = "lab_bookings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    booking_code = Column(String(32), nullable=False, unique=True, index=True)
    patient_id = Column(
        Integer, ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    hospital_id = Column(
        Integer, ForeignKey("hospitals.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lab_test_id = Column(
        Integer, ForeignKey("lab_tests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    appointment_date = Column(Date, nullable=False)
    time_slot = Column(String(32), nullable=False)
    status = Column(
        String(32), nullable=False, default="booked", index=True
    )  # booked | sample_collected | processing | report_ready | cancelled
    notes = Column(Text, nullable=True)
    report_file_name = Column(String(255), nullable=True)
    report_stored_path = Column(String(500), nullable=True)
    report_mime_type = Column(String(120), nullable=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    updated_at = Column(DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    patient = relationship("Patient")
    hospital = relationship("Hospital")
    lab_test = relationship("LabTest")
