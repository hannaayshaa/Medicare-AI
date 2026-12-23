"""Pytest fixtures and test database setup for MediCare AI."""
import os
from datetime import date, time, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

# Configure test environment before importing app modules
os.environ["DATABASE_URL"] = "sqlite:///./test_medicare_ai.db"
os.environ["REMINDER_SCHEDULER_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "rule_based"
os.environ["SMTP_ENABLED"] = "false"
os.environ["DEBUG"] = "true"

from app.core.database import Base, get_db  # noqa: E402
from app.core.permissions import UserRole  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AppointmentSlot,
    Department,
    Doctor,
    DoctorHospital,
    Hospital,
    HospitalAdmin,
    NotificationPreference,
    Patient,
    User,
)
from app.services.auth_service import clear_rate_limit_cache  # noqa: E402

TEST_DB_URL = "sqlite:///./test_medicare_ai.db"
test_engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})


@event.listens_for(test_engine, "connect")
def _sqlite_fk(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_fresh_db():
    clear_rate_limit_cache()
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture()
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded_world(db_session):
    """Create 2 hospitals, 2 hospital admins, 2 departments, 2 doctors, 2 patients, 1 platform admin, and open slots."""
    pw = hash_password("TestPass@123")
    today = date.today()

    pa = User(email="pa@test.com", password_hash=pw, role=UserRole.PLATFORM_ADMIN.value, full_name="Platform Admin", is_active=True, is_verified=True)
    db_session.add(pa)
    db_session.flush()

    h1 = Hospital(name="Alpha Care Hospital", slug="alpha-care", city="Bengaluru", address="1 MG Road", phone="111222333", email="alpha@test.com", status="approved")
    h2 = Hospital(name="Beta MedCity", slug="beta-medcity", city="Mumbai", address="2 Marine Drive", phone="444555666", email="beta@test.com", status="approved")
    db_session.add_all([h1, h2])
    db_session.flush()

    ha1_u = User(email="ha1@test.com", password_hash=pw, role=UserRole.HOSPITAL_ADMIN.value, full_name="Alpha Admin", is_active=True, is_verified=True)
    ha2_u = User(email="ha2@test.com", password_hash=pw, role=UserRole.HOSPITAL_ADMIN.value, full_name="Beta Admin", is_active=True, is_verified=True)
    db_session.add_all([ha1_u, ha2_u])
    db_session.flush()
    db_session.add(HospitalAdmin(user_id=ha1_u.id, hospital_id=h1.id))
    db_session.add(HospitalAdmin(user_id=ha2_u.id, hospital_id=h2.id))

    d1 = Department(hospital_id=h1.id, name="Dermatology", slug="dermatology", is_active=True)
    d2 = Department(hospital_id=h2.id, name="Cardiology", slug="cardiology", is_active=True)
    db_session.add_all([d1, d2])
    db_session.flush()

    doc1_u = User(email="doc1@test.com", password_hash=pw, role=UserRole.DOCTOR.value, full_name="Dr. Skin Care", is_active=True, is_verified=True)
    doc2_u = User(email="doc2@test.com", password_hash=pw, role=UserRole.DOCTOR.value, full_name="Dr. Heart Care", is_active=True, is_verified=True)
    db_session.add_all([doc1_u, doc2_u])
    db_session.flush()

    doc1 = Doctor(user_id=doc1_u.id, specialization="Dermatology", qualifications="MD", experience_years=8, consultation_fee=700, approval_status="approved")
    doc2 = Doctor(user_id=doc2_u.id, specialization="Cardiology", qualifications="DM", experience_years=12, consultation_fee=950, approval_status="approved")
    db_session.add_all([doc1, doc2])
    db_session.flush()

    db_session.add(DoctorHospital(doctor_id=doc1.id, hospital_id=h1.id, department_id=d1.id, approval_status="approved", is_primary=True))
    db_session.add(DoctorHospital(doctor_id=doc2.id, hospital_id=h2.id, department_id=d2.id, approval_status="approved", is_primary=True))

    p1_u = User(email="pat1@test.com", password_hash=pw, role=UserRole.PATIENT.value, full_name="Patient One", is_active=True, is_verified=True)
    p2_u = User(email="pat2@test.com", password_hash=pw, role=UserRole.PATIENT.value, full_name="Patient Two", is_active=True, is_verified=True)
    db_session.add_all([p1_u, p2_u])
    db_session.flush()

    pat1 = Patient(user_id=p1_u.id, gender="Female", address="Addr 1", consent_accepted=True)
    pat2 = Patient(user_id=p2_u.id, gender="Male", address="Addr 2", consent_accepted=True)
    db_session.add_all([pat1, pat2])
    db_session.flush()

    for u in [pa, ha1_u, ha2_u, doc1_u, doc2_u, p1_u, p2_u]:
        db_session.add(NotificationPreference(user_id=u.id))

    s1 = AppointmentSlot(doctor_id=doc1.id, hospital_id=h1.id, slot_date=today, start_time=time(10, 0), end_time=time(10, 30), consultation_type="both", is_booked=False, is_blocked=False)
    s2 = AppointmentSlot(doctor_id=doc1.id, hospital_id=h1.id, slot_date=today + timedelta(days=1), start_time=time(11, 0), end_time=time(11, 30), consultation_type="both", is_booked=False, is_blocked=False)
    s3 = AppointmentSlot(doctor_id=doc2.id, hospital_id=h2.id, slot_date=today, start_time=time(10, 0), end_time=time(10, 30), consultation_type="both", is_booked=False, is_blocked=False)
    db_session.add_all([s1, s2, s3])
    db_session.commit()

    return {
        "h1": h1, "h2": h2,
        "d1": d1, "d2": d2,
        "doc1": doc1, "doc2": doc2,
        "pat1": pat1, "pat2": pat2,
        "s1": s1, "s2": s2, "s3": s3,
    }


def login_headers(client: TestClient, email: str, password: str = "TestPass@123") -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
