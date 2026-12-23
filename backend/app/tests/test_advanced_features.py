"""Queue, Medical Records, Prescriptions, Analytics, AI Assistant & Frontend Smoke Tests."""
from app.tests.conftest import login_headers


def test_queue_checkin_updates_and_hospital_isolation(client, seeded_world):
    pat1_hdr = login_headers(client, "pat1@test.com")
    doc1_hdr = login_headers(client, "doc1@test.com")
    ha1_hdr = login_headers(client, "ha1@test.com")
    ha2_hdr = login_headers(client, "ha2@test.com")

    h1_id = seeded_world["h1"].id
    doc1_id = seeded_world["doc1"].id
    s1_id = seeded_world["s1"].id

    appt = client.post(
        "/api/appointments",
        headers=pat1_hdr,
        json={"hospital_id": h1_id, "doctor_id": doc1_id, "slot_id": s1_id, "consultation_type": "in_person"},
    ).json()

    # Hospital 1 approves the appointment before patient check-in
    client.patch(f"/api/appointments/{appt['id']}/status", headers=ha1_hdr, json={"status": "confirmed"})

    checkin = client.post("/api/queue/check-in", headers=pat1_hdr, json={"appointment_id": appt["id"]})
    assert checkin.status_code == 201
    tok = checkin.json()
    assert tok["position"] == 1
    assert tok["status"] == "waiting"

    # Hospital 2 admin cannot update Hospital 1 token
    cross = client.patch(f"/api/queue/tokens/{tok['id']}/status", headers=ha2_hdr, json={"status": "called"})
    assert cross.status_code == 403

    # Doctor calls next patient & completes consultation
    called = client.post(f"/api/queue/call-next?hospital_id={h1_id}", headers=doc1_hdr)
    assert called.status_code == 200
    assert called.json()["status"] == "called"

    done = client.patch(f"/api/queue/tokens/{tok['id']}/status", headers=doc1_hdr, json={"status": "completed"})
    assert done.status_code == 200
    assert done.json()["status"] == "completed"


def test_medical_records_access_control_and_prescription_pdf(client, seeded_world):
    pat1_hdr = login_headers(client, "pat1@test.com")
    pat2_hdr = login_headers(client, "pat2@test.com")
    doc1_hdr = login_headers(client, "doc1@test.com")
    doc2_hdr = login_headers(client, "doc2@test.com")
    pa_hdr = login_headers(client, "pa@test.com")

    h1_id = seeded_world["h1"].id
    doc1_id = seeded_world["doc1"].id
    pat1_id = seeded_world["pat1"].id
    s1_id = seeded_world["s1"].id

    # Book appt with Doctor 1
    appt = client.post(
        "/api/appointments",
        headers=pat1_hdr,
        json={"hospital_id": h1_id, "doctor_id": doc1_id, "slot_id": s1_id, "consultation_type": "in_person"},
    ).json()

    # Upload invalid file extension (.exe) -> rejected
    bad_up = client.post(
        "/api/medical-records/documents",
        headers=pat1_hdr,
        data={"title": "Malware", "document_type": "other"},
        files={"file": ("bad.exe", b"MZ123", "application/octet-stream")},
    )
    assert bad_up.status_code == 400

    # Upload valid PDF -> accepted
    good_up = client.post(
        "/api/medical-records/documents",
        headers=pat1_hdr,
        data={"title": "Lab Result", "document_type": "lab_report"},
        files={"file": ("lab.pdf", b"%PDF-1.4\n%test", "application/pdf")},
    )
    assert good_up.status_code == 201
    doc_rec_id = good_up.json()["id"]

    # Patient 2 cannot download Patient 1's document
    assert client.get(f"/api/medical-records/documents/{doc_rec_id}/download", headers=pat2_hdr).status_code == 403
    # Platform Admin does NOT have unrestricted access to patient medical documents
    assert client.get(f"/api/medical-records/documents?patient_id={pat1_id}", headers=pa_hdr).status_code == 403
    # Doctor 2 (no consultation with Patient 1) cannot view Patient 1 documents
    assert client.get(f"/api/medical-records/documents?patient_id={pat1_id}", headers=doc2_hdr).status_code == 403
    # Doctor 1 (treating doctor) CAN view Patient 1 documents
    assert client.get(f"/api/medical-records/documents?patient_id={pat1_id}", headers=doc1_hdr).status_code == 200

    # Doctor 1 creates consultation note & prescription
    note = client.post(
        "/api/medical-records/consultations",
        headers=doc1_hdr,
        json={"appointment_id": appt["id"], "clinical_notes": "Mild eczema observed.", "mark_completed": True},
    )
    assert note.status_code == 201

    rx = client.post(
        "/api/prescriptions",
        headers=doc1_hdr,
        json={
            "appointment_id": appt["id"],
            "doctor_notes": "Apply moisturizer twice daily.",
            "items": [
                {
                    "medicine_name": "Emollient Cream",
                    "dosage": "Topical",
                    "frequency": "Twice daily",
                    "duration": "14 days",
                }
            ],
        },
    )
    assert rx.status_code == 201
    rx_id = rx.json()["id"]

    # Patient 1 downloads prescription PDF
    pdf_resp = client.get(f"/api/prescriptions/{rx_id}/pdf", headers=pat1_hdr)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")


def test_analytics_and_recommendations(client, seeded_world):
    pat1_hdr = login_headers(client, "pat1@test.com")
    ha1_hdr = login_headers(client, "ha1@test.com")
    pa_hdr = login_headers(client, "pa@test.com")

    # Smart recommendation for Dermatology
    rec = client.post(
        "/api/appointments/recommendations",
        json={"department_name": "Dermatology", "preferred_time_window": "morning", "consultation_type": "in_person"},
    )
    assert rec.status_code == 200
    assert len(rec.json()) >= 1
    assert rec.json()[0]["specialization"] == "Dermatology"

    # Book 1 appointment at Hospital 1
    client.post(
        "/api/appointments",
        headers=pat1_hdr,
        json={
            "hospital_id": seeded_world["h1"].id,
            "doctor_id": seeded_world["doc1"].id,
            "slot_id": seeded_world["s1"].id,
            "consultation_type": "in_person",
        },
    )

    h_an = client.get("/api/analytics/hospital", headers=ha1_hdr)
    assert h_an.status_code == 200
    assert h_an.json()["summary"]["total_appointments"] == 1

    p_an = client.get("/api/analytics/platform", headers=pa_hdr)
    assert p_an.status_code == 200
    assert p_an.json()["summary"]["total_hospitals"] == 2
    assert p_an.json()["summary"]["total_appointments"] == 1

    csv_resp = client.get("/api/analytics/export-csv", headers=ha1_hdr)
    assert csv_resp.status_code == 200
    assert "appointment_code" in csv_resp.text


def test_ai_chatbot_navigation_and_safety_rules(client, seeded_world):
    # Skin query suggests Dermatology + Dr. Skin Care
    resp = client.post(
        "/api/chatbot/message",
        json={"message": "I have a skin-related concern. Which doctor should I consult?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "Dermatology" in data["suggested_departments"]
    assert len(data["doctors"]) >= 1
    assert data["is_emergency"] is False
    assert "does not diagnose" in data["disclaimer"]

    # Emergency red-flag symptom triggers urgent emergency guidance
    em = client.post(
        "/api/chatbot/message",
        json={"message": "I have severe chest pain and cannot breathe"},
    )
    assert em.status_code == 200
    assert em.json()["is_emergency"] is True
    assert "emergency" in em.json()["reply"].lower()


def test_frontend_static_and_health_routes(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    for page in [
        "/pages/login.html",
        "/pages/register.html",
        "/pages/hospitals.html",
        "/pages/doctors.html",
        "/pages/book-appointment.html",
        "/pages/patient-dashboard.html",
        "/pages/doctor-dashboard.html",
        "/pages/hospital-admin-dashboard.html",
        "/pages/platform-admin-dashboard.html",
        "/pages/admin.html",
        "/pages/chatbot.html",
        "/pages/report-explainer.html",
        "/pages/teleconsultation.html",
        "/pages/beds.html",
        "/pages/pharmacy.html",
        "/pages/lab-tests.html",
        "/pages/emergency.html",
    ]:
        r = client.get(page)
        assert r.status_code == 200, f"Failed serving {page}"


def test_report_explainer_teleconsult_beds_pharmacy_labs_emergency(client, seeded_world):
    pat1_hdr = login_headers(client, "pat1@test.com")
    pat2_hdr = login_headers(client, "pat2@test.com")
    ha1_hdr = login_headers(client, "ha1@test.com")
    ha2_hdr = login_headers(client, "ha2@test.com")

    h1_id = seeded_world["h1"].id
    doc1_id = seeded_world["doc1"].id
    s1_id = seeded_world["s1"].id

    # 1. AI Medical Report Explainer
    exp = client.post(
        "/api/report-explainer/explain",
        json={"report_text": "Hemoglobin: 11.2 g/dL Low, HbA1c: 6.2%, LDL Cholesterol: 145 mg/dL"},
    )
    assert exp.status_code == 200
    exp_data = exp.json()
    assert len(exp_data["key_terms"]) >= 3
    assert "does not diagnose" in exp_data["disclaimer"]

    # 2. Teleconsultation session authorization
    appt = client.post(
        "/api/appointments",
        headers=pat1_hdr,
        json={"hospital_id": h1_id, "doctor_id": doc1_id, "slot_id": s1_id, "consultation_type": "online"},
    ).json()
    assert client.get(f"/api/teleconsult/sessions/{appt['id']}", headers=pat1_hdr).status_code == 200
    assert client.get(f"/api/teleconsult/sessions/{appt['id']}", headers=pat2_hdr).status_code == 403

    # 3. Hospital Bed Availability & strict staff authorization
    bed_payload = {
        "hospital_id": h1_id,
        "ward_name": "General Ward",
        "bed_category": "general",
        "total_beds": 20,
        "available_beds": 15,
        "occupied_beds": 5,
        "reserved_beds": 0,
    }
    assert client.post("/api/beds", headers=pat1_hdr, json=bed_payload).status_code == 403
    assert client.post("/api/beds", headers=ha2_hdr, json=bed_payload).status_code == 403
    bed_res = client.post("/api/beds", headers=ha1_hdr, json=bed_payload)
    assert bed_res.status_code == 201
    bed_id = bed_res.json()["id"]
    upd_bed = client.put(
        f"/api/beds/{bed_id}",
        headers=ha1_hdr,
        json={"available_beds": 14, "occupied_beds": 6, "reserved_beds": 0},
    )
    assert upd_bed.status_code == 200
    assert upd_bed.json()["available_beds"] == 14
    assert client.get("/api/beds").json()["hospital_summaries"][0]["general_available"] >= 14

    # 4. Online Pharmacy
    med = client.post(
        "/api/pharmacy/medicines",
        headers=ha1_hdr,
        json={"name": "Paracetamol 500mg", "unit_price": 25.0, "stock_quantity": 10},
    )
    assert med.status_code == 201
    med_id = med.json()["id"]
    ord_res = client.post(
        "/api/pharmacy/orders",
        headers=pat1_hdr,
        json={
            "hospital_id": h1_id,
            "delivery_address": "42 Health Street",
            "contact_phone": "9876543210",
            "items": [{"medicine_id": med_id, "quantity": 2}],
        },
    )
    assert ord_res.status_code == 201
    assert ord_res.json()["total_amount"] == 50.0
    assert client.patch(
        f"/api/pharmacy/orders/{ord_res.json()['id']}/status",
        headers=ha1_hdr,
        json={"status": "dispatched"},
    ).json()["status"] == "dispatched"

    # 5. Laboratory Test Booking & Report Upload/Download
    lt = client.post(
        "/api/labs/tests",
        headers=ha1_hdr,
        json={"name": "Complete Blood Count", "category": "Hematology", "price": 450.0},
    )
    assert lt.status_code == 201
    lb = client.post(
        "/api/labs/bookings",
        headers=pat1_hdr,
        json={"hospital_id": h1_id, "lab_test_id": lt.json()["id"], "appointment_date": "2026-12-20", "time_slot": "08:30 - 09:00"},
    )
    assert lb.status_code == 201
    lb_id = lb.json()["id"]
    up_rep = client.post(
        f"/api/labs/bookings/{lb_id}/report",
        headers=ha1_hdr,
        files={"file": ("cbc_report.pdf", b"%PDF-1.4\n%cbc", "application/pdf")},
    )
    assert up_rep.status_code == 200
    assert up_rep.json()["status"] == "report_ready"
    dl_rep = client.get(f"/api/labs/bookings/{lb_id}/report/download", headers=pat1_hdr)
    assert dl_rep.status_code == 200
    assert dl_rep.content.startswith(b"%PDF")

    # 6. Emergency Assistance
    em = client.get("/api/emergency/hospitals?city=Bengaluru")
    assert em.status_code == 200
    assert len(em.json()["national_emergency_numbers"]) >= 2
    assert len(em.json()["hospitals"]) >= 1

    # 7. Hospital & Platform Activity Feed records all frontend->backend actions
    h_act = client.get("/api/hospitals/my-hospital/activity", headers=ha1_hdr)
    assert h_act.status_code == 200
    actions = {a["action"] for a in h_act.json()}
    assert "PHARMACY_ORDER_CREATED" in actions
    assert "LAB_BOOKING_CREATED" in actions
    assert "TELECONSULT_SESSION_OPENED" in actions
    assert "BED_AVAILABILITY_UPDATED" in actions

    # Hospital 2 admin does not see Hospital 1 activity
    h2_act = client.get("/api/hospitals/my-hospital/activity", headers=ha2_hdr)
    assert h2_act.status_code == 200
    assert len(h2_act.json()) == 0

    pa_hdr = login_headers(client, "pa@test.com")
    p_logs = client.get("/api/admin/audit-logs", headers=pa_hdr)
    assert p_logs.status_code == 200
    assert any(l["actor_name"] == "Patient One" for l in p_logs.json())
