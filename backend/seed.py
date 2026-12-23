"""Database seeding script for MediCare AI.

Seeds:
- 1 Platform Admin
- 3 Hospitals (with 3 Hospital Admins)
- 8+ Departments across the 3 hospitals
- 15 Doctors (with hospital/department associations & weekly availability schedules)
- 20 Fictional Patients
- Sample Appointments (past completed, today's confirmed, upcoming confirmed, cancelled)
- Sample Queue Tokens for today
- Sample Consultation Records, Prescriptions, and Notifications

Usage:
    python seed.py          # Seed if empty
    python seed.py --reset  # Drop & recreate tables and reseed
"""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import sys

from app.core.database import Base, SessionLocal, engine
from app.core.permissions import UserRole
from app.core.security import hash_password
from app.models import (
    Appointment,
    AppointmentSlot,
    ConsultationRecord,
    Department,
    Doctor,
    DoctorAvailability,
    DoctorHospital,
    Hospital,
    HospitalAdmin,
    HospitalBed,
    LabBooking,
    LabTest,
    Medicine,
    Notification,
    NotificationPreference,
    Patient,
    PharmacyOrder,
    PharmacyOrderItem,
    Prescription,
    PrescriptionItem,
    QueueToken,
    User,
)
from app.services.appointment_service import generate_slots_for_window
from app.services.queue_service import recalculate_queue_positions


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def seed_database(reset: bool = False) -> None:
    if reset:
        print("Resetting database tables...")
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if db.query(User).count() > 0 and not reset:
            print("Database already contains data. Run with --reset to wipe and reseed.")
            return

        now = _utcnow()
        today = now.date()
        demo_pw_hash = hash_password("MediCare@123")

        # 1. Platform Admin
        platform_admin = User(
            email="platform.admin@medicare-ai.com",
            password_hash=demo_pw_hash,
            role=UserRole.PLATFORM_ADMIN.value,
            full_name="Aarav Mehta (Platform Admin)",
            phone="+91-9800000001",
            is_active=True,
            is_verified=True,
        )
        db.add(platform_admin)
        db.flush()
        db.add(NotificationPreference(user_id=platform_admin.id))

        # 2. 3 Partner Hospitals
        hospitals_spec = [
            {
                "name": "Apex Care Multi-Specialty Hospital",
                "slug": "apex-care-hospital",
                "city": "Bengaluru",
                "state": "Karnataka",
                "address": "42 MG Road, Indiranagar, Bengaluru 560038",
                "phone": "+91-80-4123-8800",
                "emergency_phone": "+91-80-4123-9911",
                "lat": 12.9716,
                "lng": 77.5946,
                "email": "care@apexhospital.com",
                "website": "https://apexhospital.medicare-ai.com",
                "image_url": "/assets/images/hospital-1.svg",
                "logo_url": "/assets/images/logo-apex.svg",
                "description": "Leading quaternary care multi-specialty center featuring cardiac sciences, neurosciences, dermatology, and 24/7 digital diagnostics.",
                "facilities": ["24/7 Emergency", "ICU & NICU", "Digital MRI & CT", "Pharmacy", "Teleconsultation", "Blood Bank"],
                "operating_hours": {"Mon - Sat": "08:00 - 21:00", "Sunday": "09:00 - 16:00", "Emergency": "24/7"},
                "admin_name": "Priya Nair",
                "admin_email": "hospital.admin@medicare-ai.com",
            },
            {
                "name": "Horizon MedCity & Research Institute",
                "slug": "horizon-medcity",
                "city": "Mumbai",
                "state": "Maharashtra",
                "address": "18 Marine Drive West, Bandra, Mumbai 400050",
                "phone": "+91-22-6754-9900",
                "emergency_phone": "+91-22-6754-9111",
                "lat": 19.0760,
                "lng": 72.8777,
                "email": "info@horizonmedcity.com",
                "website": "https://horizonmedcity.medicare-ai.com",
                "image_url": "/assets/images/hospital-2.svg",
                "logo_url": "/assets/images/logo-horizon.svg",
                "description": "Modern clinical research and tertiary care hospital known for orthopedics, pediatrics, ophthalmology, and minimally invasive surgery.",
                "facilities": ["24/7 Trauma Care", "Robotic Surgery", "Pediatric ICU", "Diagnostic Lab", "Pharmacy", "Valet Parking"],
                "operating_hours": {"Mon - Sat": "08:00 - 20:00", "Sunday": "10:00 - 15:00", "Emergency": "24/7"},
                "admin_name": "Rohan Deshmukh",
                "admin_email": "admin.horizon@medicare-ai.com",
            },
            {
                "name": "Lifeline Metro Medical Center",
                "slug": "lifeline-metro-center",
                "city": "Hyderabad",
                "state": "Telangana",
                "address": "105 Jubilee Hills Road, Hyderabad 500033",
                "phone": "+91-40-2355-7700",
                "emergency_phone": "+91-40-2355-7911",
                "lat": 17.3850,
                "lng": 78.4867,
                "email": "desk@lifelinemetro.com",
                "website": "https://lifelinemetro.medicare-ai.com",
                "image_url": "/assets/images/hospital-3.svg",
                "logo_url": "/assets/images/logo-lifeline.svg",
                "description": "Patient-first neighborhood & specialty hospital offering cardiology, ENT, general medicine, and rapid outpatient clinics.",
                "facilities": ["Outpatient Clinics", "24/7 Pharmacy", "Pathology Lab", "Day Care Surgery", "Telehealth Lounge"],
                "operating_hours": {"Mon - Sun": "08:00 - 21:00", "Emergency": "24/7"},
                "admin_name": "Sneha Reddy",
                "admin_email": "admin.lifeline@medicare-ai.com",
            },
        ]

        hospitals = []
        for idx, hspec in enumerate(hospitals_spec):
            hosp = Hospital(
                name=hspec["name"],
                slug=hspec["slug"],
                city=hspec["city"],
                state=hspec["state"],
                address=hspec["address"],
                phone=hspec["phone"],
                emergency_phone=hspec["emergency_phone"],
                has_emergency_dept=True,
                latitude=hspec["lat"],
                longitude=hspec["lng"],
                email=hspec["email"],
                website=hspec["website"],
                image_url=hspec["image_url"],
                logo_url=hspec["logo_url"],
                description=hspec["description"],
                facilities=hspec["facilities"],
                operating_hours=hspec["operating_hours"],
                status="approved",
                approved_by=platform_admin.id,
                approved_at=now,
            )
            db.add(hosp)
            db.flush()
            hospitals.append(hosp)

            ha_user = User(
                email=hspec["admin_email"],
                password_hash=demo_pw_hash,
                role=UserRole.HOSPITAL_ADMIN.value,
                full_name=hspec["admin_name"],
                phone=f"+91-980000010{idx+1}",
                is_active=True,
                is_verified=True,
            )
            db.add(ha_user)
            db.flush()
            db.add(
                HospitalAdmin(
                    user_id=ha_user.id,
                    hospital_id=hosp.id,
                    title="Chief Hospital Administrator",
                    is_primary=True,
                )
            )
            db.add(NotificationPreference(user_id=ha_user.id))

        # 3. 8 Core Departments (distributed across the 3 hospitals)
        dept_catalog = [
            ("Cardiology", "cardiology", "Heart care, hypertension, ECG, and interventional cardiology.", "heart-pulse", 900),
            ("Dermatology", "dermatology", "Skin, hair, nail care, allergies, and dermatologic procedures.", "sparkles", 700),
            ("Orthopedics", "orthopedics", "Bone, joint, spine care, sports injuries, and rehabilitation.", "bone", 800),
            ("Pediatrics", "pediatrics", "Comprehensive infant, child, and adolescent healthcare.", "baby", 650),
            ("Neurology", "neurology", "Brain, nerve, migraine, and neurological disorder care.", "brain", 950),
            ("ENT", "ent", "Ear, nose, throat, sinus, and hearing specialists.", "ear", 650),
            ("Ophthalmology", "ophthalmology", "Eye examinations, vision care, and cataract specialists.", "eye", 700),
            ("General Medicine", "general-medicine", "Primary care, fever clinics, preventive health, and chronic care.", "stethoscope", 500),
        ]

        # Map (hospital_idx, dept_name) -> Department
        dept_map = {}
        for h_idx, hosp in enumerate(hospitals):
            for name, slug, desc, icon, fee in dept_catalog:
                d = Department(
                    hospital_id=hosp.id,
                    name=name,
                    slug=slug,
                    description=desc,
                    icon=icon,
                    consultation_fee_default=fee,
                    is_active=True,
                )
                db.add(d)
                db.flush()
                dept_map[(h_idx, name)] = d

        # 4. 15 Doctors across hospitals & departments
        doctors_spec = [
            ("Dr. Ananya Sharma", "doctor@medicare-ai.com", "Cardiology", "MD, DM (Cardiology)", 14, 950, 0, "Cardiology", "Senior Interventional Cardiologist specializing in preventive heart care and echocardiography."),
            ("Dr. Vikramaditya Rao", "vikram.rao@medicare-ai.com", "Dermatology", "MD (Dermatology), DNB", 11, 750, 0, "Dermatology", "Specialist in clinical dermatology, acne therapy, eczema, and pediatric skin conditions."),
            ("Dr. Kavita Iyer", "kavita.iyer@medicare-ai.com", "Orthopedics", "MS (Ortho), Fellowship Joint Care", 12, 850, 0, "Orthopedics", "Orthopedic surgeon focused on sports medicine, knee care, and spine rehabilitation."),
            ("Dr. Arjun Menon", "arjun.menon@medicare-ai.com", "Pediatrics", "MD (Pediatrics), IAP Fellow", 9, 650, 0, "Pediatrics", "Child health specialist providing immunization, growth tracking, and pediatric consultations."),
            ("Dr. Meera Krishnan", "meera.krishnan@medicare-ai.com", "General Medicine", "MD (Internal Medicine)", 10, 550, 0, "General Medicine", "Primary care physician managing acute fevers, metabolic wellness, and preventive checkups."),
            ("Dr. Siddharth Kapoor", "siddharth.kapoor@medicare-ai.com", "Cardiology", "MD, DM (Cardiology)", 16, 1000, 1, "Cardiology", "Lead Cardiologist at Horizon MedCity focused on arrhythmia and heart failure clinics."),
            ("Dr. Neha Kulkarni", "neha.kulkarni@medicare-ai.com", "Dermatology", "MBBS, DDVL, MD", 8, 700, 1, "Dermatology", "Dermatologist treating chronic skin allergies, pigmentation, and hair health."),
            ("Dr. Rajeshwar Joshi", "rajeshwar.joshi@medicare-ai.com", "Neurology", "MD, DM (Neurology)", 15, 980, 1, "Neurology", "Neurologist specializing in migraine management, epilepsy, and peripheral neuropathy."),
            ("Dr. Tanya Bhatia", "tanya.bhatia@medicare-ai.com", "Ophthalmology", "MS (Ophthalmology)", 11, 720, 1, "Ophthalmology", "Eye specialist offering comprehensive vision exams, glaucoma screening, and cataract care."),
            ("Dr. Devansh Patel", "devansh.patel@medicare-ai.com", "Orthopedics", "MS (Orthopedics)", 13, 820, 1, "Orthopedics", "Joint and trauma care specialist with expertise in minimally invasive arthroscopy."),
            ("Dr. Farhan Siddiqui", "farhan.siddiqui@medicare-ai.com", "ENT", "MS (ENT), DNB", 10, 680, 2, "ENT", "ENT surgeon treating sinusitis, hearing loss, allergy rhinitis, and throat disorders."),
            ("Dr. Lakshmi Narayanan", "lakshmi.narayanan@medicare-ai.com", "General Medicine", "MBBS, MD (General Medicine)", 12, 520, 2, "General Medicine", "Consultant physician for comprehensive outpatient care and diabetes/hypertension management."),
            ("Dr. Pooja Deshpande", "pooja.deshpande@medicare-ai.com", "Pediatrics", "MD (Pediatrics)", 7, 620, 2, "Pediatrics", "Compassionate pediatrician for newborn wellness, childhood allergies, and acute care."),
            ("Dr. Karthik Subramanian", "karthik.subramanian@medicare-ai.com", "Neurology", "MD, DM (Neurology)", 14, 920, 2, "Neurology", "Consultant Neurologist treating headaches, stroke follow-up, and movement disorders."),
            ("Dr. Aditi Verma", "aditi.verma@medicare-ai.com", "Ophthalmology", "MS, FICO (Ophthalmology)", 9, 700, 0, "Ophthalmology", "Ophthalmologist focusing on digital eye strain, retina screening, and pediatric vision."),
        ]

        doctors = []
        for idx, (name, email, spec, qual, exp, fee, h_idx, dept_name, bio) in enumerate(doctors_spec):
            u = User(
                email=email,
                password_hash=demo_pw_hash,
                role=UserRole.DOCTOR.value,
                full_name=name,
                phone=f"+91-981100{idx+10:04d}",
                is_active=True,
                is_verified=True,
            )
            db.add(u)
            db.flush()

            doc = Doctor(
                user_id=u.id,
                specialization=spec,
                qualifications=qual,
                experience_years=exp,
                license_number=f"MCI-REG-{2020 + idx}-{1000 + idx}",
                bio=bio,
                profile_image_url=f"/assets/images/doctor-avatar-{(idx % 4) + 1}.svg",
                consultation_fee=fee,
                approval_status="approved",
                approved_by=platform_admin.id,
                approved_at=now,
            )
            db.add(doc)
            db.flush()
            doctors.append((doc, h_idx, dept_name))

            dept = dept_map[(h_idx, dept_name)]
            db.add(
                DoctorHospital(
                    doctor_id=doc.id,
                    hospital_id=hospitals[h_idx].id,
                    department_id=dept.id,
                    consultation_fee=fee,
                    approval_status="approved",
                    is_primary=True,
                    joined_at=now,
                )
            )
            db.add(NotificationPreference(user_id=u.id))

            # Also associate first 2 doctors with a second hospital (multi-hospital doctor demo!)
            if idx in (0, 1):
                alt_h_idx = 2 if idx == 0 else 1
                alt_dept = dept_map[(alt_h_idx, dept_name)]
                db.add(
                    DoctorHospital(
                        doctor_id=doc.id,
                        hospital_id=hospitals[alt_h_idx].id,
                        department_id=alt_dept.id,
                        consultation_fee=fee,
                        approval_status="approved",
                        is_primary=False,
                        joined_at=now,
                    )
                )

            # Generate daily availability & slots for next 10 days (Morning 09:00-12:00 + Evening 16:00-18:00)
            for dow in range(0, 6):
                av_m = DoctorAvailability(
                    doctor_id=doc.id,
                    hospital_id=hospitals[h_idx].id,
                    day_of_week=dow,
                    start_time=time(9, 0),
                    end_time=time(12, 0),
                    slot_duration_minutes=30,
                    consultation_type="both",
                    is_active=True,
                )
                db.add(av_m)
                av_e = DoctorAvailability(
                    doctor_id=doc.id,
                    hospital_id=hospitals[h_idx].id,
                    day_of_week=dow,
                    start_time=time(16, 0),
                    end_time=time(18, 0),
                    slot_duration_minutes=30,
                    consultation_type="both",
                    is_active=True,
                )
                db.add(av_e)

            db.flush()
            generate_slots_for_window(
                db,
                doctor_id=doc.id,
                hospital_id=hospitals[h_idx].id,
                availability_id=None,
                start_date=today,
                end_date=today + timedelta(days=10),
                start_time=time(9, 0),
                end_time=time(12, 0),
                slot_duration_minutes=30,
                consultation_type="both",
            )
            generate_slots_for_window(
                db,
                doctor_id=doc.id,
                hospital_id=hospitals[h_idx].id,
                availability_id=None,
                start_date=today,
                end_date=today + timedelta(days=10),
                start_time=time(16, 0),
                end_time=time(18, 0),
                slot_duration_minutes=30,
                consultation_type="both",
            )

            # Secondary hospital afternoon slots for multi-hospital doctors
            if idx in (0, 1):
                alt_h_idx = 2 if idx == 0 else 1
                generate_slots_for_window(
                    db,
                    doctor_id=doc.id,
                    hospital_id=hospitals[alt_h_idx].id,
                    availability_id=None,
                    start_date=today,
                    end_date=today + timedelta(days=7),
                    start_time=time(13, 0),
                    end_time=time(15, 0),
                    slot_duration_minutes=30,
                    consultation_type="both",
                )

        # 5. 20 Fictional Patients
        patient_names = [
            ("Riya Sharma", "patient@medicare-ai.com", "Female", "O+"),
            ("Kabir Verma", "kabir.verma@example.com", "Male", "A+"),
            ("Anjali Menon", "anjali.menon@example.com", "Female", "B+"),
            ("Rohan Malhotra", "rohan.malhotra@example.com", "Male", "AB+"),
            ("Sanya Gupta", "sanya.gupta@example.com", "Female", "O-"),
            ("Aditya Nair", "aditya.nair@example.com", "Male", "A-"),
            ("Nisha Kapoor", "nisha.kapoor@example.com", "Female", "B-"),
            ("Varun Rao", "varun.rao@example.com", "Male", "O+"),
            ("Divya Krishnan", "divya.k@example.com", "Female", "A+"),
            ("Pranav Joshi", "pranav.j@example.com", "Male", "B+"),
            ("Ishita Sen", "ishita.sen@example.com", "Female", "O+"),
            ("Kunal Bansal", "kunal.b@example.com", "Male", "AB-"),
            ("Mehek Chawla", "mehek.c@example.com", "Female", "A+"),
            ("Harshvardhan Roy", "harsh.roy@example.com", "Male", "B+"),
            ("Tanvi Kulkarni", "tanvi.k@example.com", "Female", "O+"),
            ("Nikhil Saxena", "nikhil.s@example.com", "Male", "A+"),
            ("Shreya Hegde", "shreya.h@example.com", "Female", "B+"),
            ("Manav Bhatia", "manav.b@example.com", "Male", "O-"),
            ("Aarti Deshmukh", "aarti.d@example.com", "Female", "AB+"),
            ("Gaurav Tiwari", "gaurav.t@example.com", "Male", "A+"),
        ]

        patients = []
        for idx, (full_name, email, gender, bg) in enumerate(patient_names):
            u = User(
                email=email,
                password_hash=demo_pw_hash,
                role=UserRole.PATIENT.value,
                full_name=full_name,
                phone=f"+91-982200{idx+10:04d}",
                is_active=True,
                is_verified=True,
            )
            db.add(u)
            db.flush()
            pat = Patient(
                user_id=u.id,
                date_of_birth=date(1985 + (idx % 18), (idx % 12) + 1, (idx % 25) + 1),
                gender=gender,
                address=f"{10 + idx} Residency Road, Sector {(idx % 5) + 1}",
                blood_group=bg,
                emergency_contact_name="Family Contact",
                emergency_contact_phone=f"+91-983300{idx+10:04d}",
                allergies="None reported" if idx % 3 != 0 else "Mild seasonal pollen allergy",
                chronic_conditions="None" if idx % 4 != 0 else "Mild hypertension (monitored)",
                consent_accepted=True,
                consent_accepted_at=now,
            )
            db.add(pat)
            db.flush()
            db.add(NotificationPreference(user_id=u.id))
            patients.append(pat)

        # 6. Sample Appointments, Queue Tokens, Consultation Records & Prescriptions
        # Book some real slots today & upcoming, plus completed historical records
        sample_appointments = []

        # Completed past consultations for Patient 0 (Riya Sharma) with Dr. Ananya Sharma & Dr. Vikramaditya Rao
        for p_idx, (doc_idx, days_offset, status_val, c_type, reason) in enumerate(
            [
                (0, -14, "completed", "in_person", "Routine cardiac wellness evaluation"),
                (1, -6, "completed", "online", "Persistent dry skin rash checkup"),
                (0, 0, "confirmed", "in_person", "Follow-up blood pressure review"),
                (2, 2, "confirmed", "online", "Online video consultation: knee stiffness review"),
                (4, -3, "cancelled", "online", "Seasonal cold (recovered)"),
                (5, -10, "completed", "in_person", "Annual heart screening"),
                (6, 0, "confirmed", "in_person", "Skin allergy consultation"),
                (7, 1, "confirmed", "online", "Recurring migraine headaches"),
                (10, -4, "completed", "in_person", "Sinus congestion evaluation"),
                (11, 0, "confirmed", "in_person", "General health checkup & fatigue"),
                (13, 3, "pending", "online", "Neurology second opinion"),
                (8, -2, "no_show", "in_person", "Annual eye exam"),
            ]
        ):
            doc, h_idx, dept_name = doctors[doc_idx]
            hosp = hospitals[h_idx]
            dept = dept_map[(h_idx, dept_name)]
            pat = patients[p_idx % len(patients)] if p_idx > 4 else patients[0]

            appt_date = today + timedelta(days=days_offset)
            s_time = time(9 + (p_idx % 3), 0)
            e_time = time(9 + (p_idx % 3), 30)

            slot = None
            if days_offset >= 0:
                slot = (
                    db.query(AppointmentSlot)
                    .filter(
                        AppointmentSlot.doctor_id == doc.id,
                        AppointmentSlot.hospital_id == hosp.id,
                        AppointmentSlot.slot_date == appt_date,
                        AppointmentSlot.is_booked.is_(False),
                    )
                    .first()
                )
                if slot:
                    s_time = slot.start_time
                    e_time = slot.end_time
                    if status_val in ("confirmed", "pending"):
                        slot.is_booked = True

            appt = Appointment(
                appointment_code=f"MC-2026-S{p_idx+1:04d}",
                patient_id=pat.id,
                doctor_id=doc.id,
                hospital_id=hosp.id,
                department_id=dept.id,
                slot_id=slot.id if slot else None,
                appointment_date=appt_date,
                start_time=s_time,
                end_time=e_time,
                consultation_type=c_type,
                status=status_val,
                reason=reason,
                symptoms_summary=reason,
                booked_at=now - timedelta(days=max(1, abs(days_offset))),
                confirmed_at=now if status_val in ("confirmed", "completed") else None,
                completed_at=now if status_val == "completed" else None,
            )
            db.add(appt)
            db.flush()
            sample_appointments.append((appt, doc, hosp, pat))

            if status_val == "completed":
                rec = ConsultationRecord(
                    appointment_id=appt.id,
                    patient_id=pat.id,
                    doctor_id=doc.id,
                    hospital_id=hosp.id,
                    chief_complaint=reason,
                    clinical_notes=(
                        f"Patient examined for {reason.lower()}. Vital signs stable. "
                        f"Discussed lifestyle, hydration, and follow-up plan."
                    ),
                    vitals={"bp": "118/78 mmHg", "pulse": "74 bpm", "temp": "98.4 F"},
                    diagnosis_summary="Stable outpatient clinical evaluation",
                    follow_up_date=today + timedelta(days=30),
                    follow_up_instructions="Continue prescribed regimen and report any new symptoms.",
                )
                db.add(rec)
                db.flush()

                rx = Prescription(
                    prescription_code=f"RX-2026-S{p_idx+1:04d}",
                    consultation_record_id=rec.id,
                    appointment_id=appt.id,
                    patient_id=pat.id,
                    doctor_id=doc.id,
                    hospital_id=hosp.id,
                    issued_date=appt_date,
                    doctor_notes="Take medications after meals. Maintain adequate hydration.",
                    valid_until=appt_date + timedelta(days=30),
                )
                db.add(rx)
                db.flush()
                db.add(
                    PrescriptionItem(
                        prescription_id=rx.id,
                        medicine_name="Vitamin D3 Cholecalciferol" if p_idx % 2 == 0 else "Cetirizine 10mg",
                        dosage="60,000 IU" if p_idx % 2 == 0 else "10 mg",
                        frequency="Once weekly" if p_idx % 2 == 0 else "Once daily at bedtime",
                        duration="4 weeks" if p_idx % 2 == 0 else "10 days",
                        instructions="Take after dinner with water.",
                    )
                )

        # Create active Queue Tokens for today's confirmed appointments with Dr. Ananya Sharma (doc 0)
        doc0, h0_idx, _ = doctors[0]
        for q_i in range(1, 4):
            pat_q = patients[q_i]
            slot_q = (
                db.query(AppointmentSlot)
                .filter(
                    AppointmentSlot.doctor_id == doc0.id,
                    AppointmentSlot.hospital_id == hospitals[0].id,
                    AppointmentSlot.slot_date == today,
                    AppointmentSlot.is_booked.is_(False),
                )
                .first()
            )
            if slot_q:
                slot_q.is_booked = True
                a_q = Appointment(
                    appointment_code=f"MC-2026-Q{q_i:04d}",
                    patient_id=pat_q.id,
                    doctor_id=doc0.id,
                    hospital_id=hospitals[0].id,
                    department_id=dept_map[(0, "Cardiology")].id,
                    slot_id=slot_q.id,
                    appointment_date=today,
                    start_time=slot_q.start_time,
                    end_time=slot_q.end_time,
                    consultation_type="in_person",
                    status="confirmed",
                    reason="Scheduled cardiology consultation",
                    booked_at=now,
                    confirmed_at=now,
                )
                db.add(a_q)
                db.flush()
                db.add(
                    QueueToken(
                        token_number=f"Q-H{hospitals[0].id}D{doc0.id}-{q_i:03d}",
                        token_sequence=q_i,
                        hospital_id=hospitals[0].id,
                        doctor_id=doc0.id,
                        appointment_id=a_q.id,
                        patient_id=pat_q.id,
                        queue_date=today,
                        status="in_consultation" if q_i == 1 else "waiting",
                        position=0 if q_i == 1 else q_i - 1,
                        estimated_wait_minutes=0 if q_i == 1 else (q_i - 1) * 12,
                    )
                )

        # Also check in Riya Sharma's today appointment into queue
        riya_today = (
            db.query(Appointment)
            .filter(
                Appointment.patient_id == patients[0].id,
                Appointment.appointment_date == today,
                Appointment.status == "confirmed",
            )
            .first()
        )
        if riya_today:
            db.add(
                QueueToken(
                    token_number=f"Q-H{riya_today.hospital_id}D{riya_today.doctor_id}-004",
                    token_sequence=4,
                    hospital_id=riya_today.hospital_id,
                    doctor_id=riya_today.doctor_id,
                    appointment_id=riya_today.id,
                    patient_id=patients[0].id,
                    queue_date=today,
                    status="waiting",
                    position=3,
                    estimated_wait_minutes=36,
                )
            )
            recalculate_queue_positions(db, riya_today.hospital_id, riya_today.doctor_id, today)

        # Sample Notifications for Riya Sharma (demo patient)
        db.add(
            Notification(
                user_id=patients[0].user_id,
                hospital_id=hospitals[0].id,
                notification_type="appointment_confirmation",
                title="Appointment Confirmed",
                message="Your appointment with Dr. Ananya Sharma at Apex Care Multi-Specialty Hospital is confirmed for today.",
                channel="both",
                status="sent",
                sent_at=now,
                dedup_key="seed_notif_1",
            )
        )
        db.add(
            Notification(
                user_id=patients[0].user_id,
                hospital_id=hospitals[0].id,
                notification_type="prescription_ready",
                title="Prescription Ready for Download",
                message="Your digital prescription from Dr. Vikramaditya Rao is available to view and download as PDF.",
                channel="in_app",
                status="sent",
                sent_at=now,
                dedup_key="seed_notif_2",
            )
        )

        # 7. Hospital Bed Availability (General & ICU per hospital/department)
        # Matches: Apex Care (15 General, 4 ICU), Horizon MedCity (12 General, 3 ICU), Lifeline Metro (20 General, 6 ICU)
        bed_specs = [
            (0, "General Medicine", "General Ward A", "general", 40, 10, 26, 4),
            (0, "Orthopedics", "Surgical Recovery Ward", "general", 20, 5, 13, 2),
            (0, "Cardiology", "Cardiac ICU", "icu", 16, 4, 11, 1),
            (1, "General Medicine", "Horizon General Ward", "general", 35, 12, 20, 3),
            (1, "Neurology", "Neuro ICU", "icu", 12, 3, 8, 1),
            (2, "General Medicine", "Lifeline Metro General Ward", "general", 45, 20, 21, 4),
            (2, "Cardiology", "Metro Critical Care ICU", "icu", 18, 6, 10, 2),
        ]
        for h_idx, d_name, w_name, cat, tot, avail, occ, res in bed_specs:
            db.add(
                HospitalBed(
                    hospital_id=hospitals[h_idx].id,
                    department_id=dept_map[(h_idx, d_name)].id,
                    ward_name=w_name,
                    bed_category=cat,
                    total_beds=tot,
                    available_beds=avail,
                    occupied_beds=occ,
                    reserved_beds=res,
                    updated_by=platform_admin.id,
                )
            )

        # 8. Online Pharmacy Medicines & Sample Order
        med_specs = [
            (0, "Vitamin D3 Cholecalciferol 60000 IU", "Cholecalciferol", "Supplements", "Softgel Capsule", 140.00, 120, False),
            (0, "Cetirizine 10mg", "Cetirizine Hydrochloride", "Allergy", "Tablet", 35.00, 200, False),
            (0, "Atorvastatin 10mg", "Atorvastatin", "Cardiology", "Tablet", 95.00, 80, True),
            (0, "Paracetamol 500mg", "Acetaminophen", "General", "Tablet", 25.00, 350, False),
            (1, "Azithromycin 500mg", "Azithromycin", "Antibiotic", "Tablet", 115.00, 90, True),
            (1, "Pantoprazole 40mg", "Pantoprazole", "Gastro", "Tablet", 65.00, 160, False),
            (2, "Metformin 500mg", "Metformin", "Endocrinology", "Tablet", 55.00, 180, True),
            (2, "Emollient Skin Cream", "Ceramide Moisturizer", "Dermatology", "Cream 100g", 260.00, 65, False),
        ]
        seeded_meds = []
        for h_idx, m_name, gen, cat, form, price, stock, req_rx in med_specs:
            m = Medicine(
                hospital_id=hospitals[h_idx].id,
                name=m_name,
                generic_name=gen,
                category=cat,
                dosage_form=form,
                unit_price=price,
                stock_quantity=stock,
                requires_prescription=req_rx,
                is_available=True,
            )
            db.add(m)
            db.flush()
            seeded_meds.append(m)

        sample_order = PharmacyOrder(
            order_code="PH-2026-S0001",
            patient_id=patients[0].id,
            hospital_id=hospitals[0].id,
            delivery_address=patients[0].address or "Bengaluru",
            contact_phone="+91-9822000010",
            total_amount=175.00,
            status="dispatched",
            notes="Leave at reception if unavailable",
        )
        db.add(sample_order)
        db.flush()
        db.add(PharmacyOrderItem(order_id=sample_order.id, medicine_id=seeded_meds[0].id, medicine_name=seeded_meds[0].name, quantity=1, unit_price=140.00, subtotal=140.00))
        db.add(PharmacyOrderItem(order_id=sample_order.id, medicine_id=seeded_meds[1].id, medicine_name=seeded_meds[1].name, quantity=1, unit_price=35.00, subtotal=35.00))

        # 9. Laboratory Tests & Sample Booking
        lab_specs = [
            (0, "Complete Blood Count (CBC)", "Hematology", "Measures hemoglobin, WBC, RBC, and platelets.", "No fasting required.", 6, 450.00),
            (0, "Lipid Profile", "Cardiology Labs", "Measures Total Cholesterol, LDL, HDL, and Triglycerides.", "10-12 hours overnight fasting recommended.", 12, 850.00),
            (0, "HbA1c (Glycated Hemoglobin)", "Diabetes Care", "Average blood sugar levels over the last 3 months.", "No fasting required.", 8, 600.00),
            (1, "Thyroid Function Test (TSH, T3, T4)", "Endocrinology", "Evaluates thyroid gland hormone balance.", "Morning sample preferred.", 12, 750.00),
            (1, "Liver Function Test (LFT)", "Biochemistry", "Checks ALT, AST, Bilirubin, and Albumin.", "Fasting for 8 hours advised.", 12, 800.00),
            (2, "Kidney Function Test (KFT)", "Nephrology Labs", "Measures serum creatinine, urea, and electrolytes.", "Hydrate normally before test.", 10, 700.00),
            (2, "Vitamin D & Vitamin B12 Panel", "Wellness", "Checks Vitamin D (25-OH) and B12 levels.", "No special preparation required.", 24, 1400.00),
        ]
        seeded_tests = []
        for h_idx, t_name, cat, desc, prep, tat, price in lab_specs:
            lt = LabTest(
                hospital_id=hospitals[h_idx].id,
                name=t_name,
                category=cat,
                description=desc,
                preparation_instructions=prep,
                turnaround_hours=tat,
                price=price,
                is_active=True,
            )
            db.add(lt)
            db.flush()
            seeded_tests.append(lt)

        db.add(
            LabBooking(
                booking_code="LAB-2026-S0001",
                patient_id=patients[0].id,
                hospital_id=hospitals[0].id,
                lab_test_id=seeded_tests[0].id,
                appointment_date=today + timedelta(days=1),
                time_slot="08:30 - 09:00",
                status="booked",
                notes="Routine wellness CBC panel",
            )
        )

        db.commit()
        print("MediCare AI database seeded successfully!")
        print("Demo accounts (Password for all: MediCare@123):")
        print("  Platform Admin : platform.admin@medicare-ai.com")
        print("  Hospital Admin : hospital.admin@medicare-ai.com")
        print("  Doctor         : doctor@medicare-ai.com")
        print("  Patient        : patient@medicare-ai.com")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed MediCare AI database")
    parser.add_argument("--reset", action="store_true", help="Drop all tables and reseed")
    args = parser.parse_args()
    seed_database(reset=args.reset)
