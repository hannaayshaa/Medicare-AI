"""Authentication, RBAC, Hospital Isolation, and Booking Tests."""
from app.tests.conftest import login_headers


def test_patient_registration_login_and_invalid_credentials(client):
    reg = client.post(
        "/api/auth/register/patient",
        json={
            "full_name": "Test Patient",
            "email": "newpat@test.com",
            "phone": "9876543210",
            "date_of_birth": "1998-05-10",
            "gender": "Female",
            "address": "123 Health Ave",
            "password": "StrongPass@123",
            "consent_accepted": True,
        },
    )
    assert reg.status_code == 201
    assert reg.json()["user"]["role"] == "patient"

    bad = client.post(
        "/api/auth/login",
        json={"email": "newpat@test.com", "password": "WrongPassword"},
    )
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Invalid email or password."

    good = client.post(
        "/api/auth/login",
        json={"email": "newpat@test.com", "password": "StrongPass@123"},
    )
    assert good.status_code == 200
    assert "access_token" in good.json()


def test_forgot_and_reset_password(client, seeded_world):
    fp = client.post("/api/auth/forgot-password", json={"email": "pat1@test.com"})
    assert fp.status_code == 200
    token = fp.json()["dev_reset_token"]
    assert token

    rp = client.post(
        "/api/auth/reset-password",
        json={"token": token, "new_password": "NewStrongPass@456"},
    )
    assert rp.status_code == 200

    login = client.post(
        "/api/auth/login",
        json={"email": "pat1@test.com", "password": "NewStrongPass@456"},
    )
    assert login.status_code == 200


def test_doctor_registration_requires_hospital_admin_approval(client, seeded_world):
    h1_id = seeded_world["h1"].id
    d1_id = seeded_world["d1"].id

    reg = client.post(
        "/api/auth/register/doctor",
        json={
            "full_name": "Dr. Pending",
            "email": "pendingdoc@test.com",
            "phone": "9988776655",
            "specialization": "Dermatology",
            "qualifications": "MBBS, MD",
            "experience_years": 5,
            "hospital_id": h1_id,
            "department_id": d1_id,
            "consultation_fee": 600,
            "password": "StrongPass@123",
        },
    )
    assert reg.status_code == 201
    doc_id = reg.json()["doctor_id"]

    # Should NOT appear in public doctor list before approval
    pub = client.get("/api/doctors").json()
    assert not any(d["id"] == doc_id for d in pub)

    # Hospital 2 admin CANNOT approve Hospital 1's doctor
    ha2_hdr = login_headers(client, "ha2@test.com")
    cross = client.post(f"/api/doctors/{doc_id}/hospital/{h1_id}/approve", headers=ha2_hdr)
    assert cross.status_code == 403

    # Hospital 1 admin CAN approve
    ha1_hdr = login_headers(client, "ha1@test.com")
    ok = client.post(f"/api/doctors/{doc_id}/hospital/{h1_id}/approve", headers=ha1_hdr)
    assert ok.status_code == 200
    assert ok.json()["approval_status"] == "approved"

    # Now publicly bookable
    pub2 = client.get("/api/doctors").json()
    assert any(d["id"] == doc_id for d in pub2)


def test_hospital_creation_and_isolation(client, seeded_world):
    pa_hdr = login_headers(client, "pa@test.com")
    pat_hdr = login_headers(client, "pat1@test.com")
    ha1_hdr = login_headers(client, "ha1@test.com")
    h2_id = seeded_world["h2"].id

    # Patient cannot create hospital
    denied = client.post(
        "/api/admin/hospitals",
        headers=pat_hdr,
        json={"name": "Rogue", "city": "Delhi", "address": "1 St", "phone": "1234567", "email": "r@r.com"},
    )
    assert denied.status_code == 403

    # Platform admin creates hospital
    created = client.post(
        "/api/admin/hospitals",
        headers=pa_hdr,
        json={"name": "Gamma Hospital", "city": "Pune", "address": "10 FC Road", "phone": "9876543210", "email": "gamma@test.com"},
    )
    assert created.status_code == 201
    assert created.json()["name"] == "Gamma Hospital"

    # Hospital 1 admin cannot create department in Hospital 2
    cross_dept = client.post(
        f"/api/departments/hospital/{h2_id}",
        headers=ha1_hdr,
        json={"name": "Oncology"},
    )
    assert cross_dept.status_code == 403


def test_booking_double_booking_cancel_and_reschedule(client, seeded_world):
    pat1_hdr = login_headers(client, "pat1@test.com")
    pat2_hdr = login_headers(client, "pat2@test.com")

    h1_id = seeded_world["h1"].id
    d1_id = seeded_world["d1"].id
    doc1_id = seeded_world["doc1"].id
    s1_id = seeded_world["s1"].id
    s2_id = seeded_world["s2"].id

    # 1. Successful booking starts as pending hospital approval
    book = client.post(
        "/api/appointments",
        headers=pat1_hdr,
        json={
            "hospital_id": h1_id,
            "department_id": d1_id,
            "doctor_id": doc1_id,
            "slot_id": s1_id,
            "consultation_type": "in_person",
            "reason": "Skin check",
        },
    )
    assert book.status_code == 201
    appt_id = book.json()["id"]
    assert book.json()["status"] == "pending"
    assert book.json()["patient_email"] == "pat1@test.com"

    # Hospital 1 Admin approves the appointment -> status becomes confirmed & patient gets notification
    ha1_hdr = login_headers(client, "ha1@test.com")
    appr = client.patch(
        f"/api/appointments/{appt_id}/status",
        headers=ha1_hdr,
        json={"status": "confirmed"},
    )
    assert appr.status_code == 200
    assert appr.json()["status"] == "confirmed"

    notifs = client.get("/api/notifications", headers=pat1_hdr).json()
    assert any("Hospital Approved" in n["title"] for n in notifs)

    # 2. Double booking same slot by Patient 2 must fail with 409
    double_book = client.post(
        "/api/appointments",
        headers=pat2_hdr,
        json={
            "hospital_id": h1_id,
            "department_id": d1_id,
            "doctor_id": doc1_id,
            "slot_id": s1_id,
            "consultation_type": "in_person",
        },
    )
    assert double_book.status_code == 409

    # 3. Reschedule to s2_id releases s1_id and books s2_id
    resched = client.post(
        f"/api/appointments/{appt_id}/reschedule",
        headers=pat1_hdr,
        json={"new_slot_id": s2_id, "reason": "Need next day"},
    )
    assert resched.status_code == 200
    new_appt_id = resched.json()["id"]
    assert resched.json()["slot_id"] == s2_id

    # Now s1_id is free again for Patient 2
    rebook_s1 = client.post(
        "/api/appointments",
        headers=pat2_hdr,
        json={
            "hospital_id": h1_id,
            "department_id": d1_id,
            "doctor_id": doc1_id,
            "slot_id": s1_id,
            "consultation_type": "in_person",
        },
    )
    assert rebook_s1.status_code == 201

    # 4. Unauthorized cancellation by Patient 2 on Patient 1's appointment fails
    unauth_cancel = client.post(
        f"/api/appointments/{new_appt_id}/cancel",
        headers=pat2_hdr,
        json={"cancellation_reason": "Malicious"},
    )
    assert unauth_cancel.status_code == 403

    # 5. Authorized cancellation by Patient 1 succeeds and releases s2_id
    cancel_ok = client.post(
        f"/api/appointments/{new_appt_id}/cancel",
        headers=pat1_hdr,
        json={"cancellation_reason": "Plans changed"},
    )
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "cancelled"

    slots = client.get(f"/api/doctors/{doc1_id}/slots?hospital_id={h1_id}").json()
    assert any(s["id"] == s2_id for s in slots)
