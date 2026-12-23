from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.appointment import Appointment, AppointmentSlot
from app.models.department import Department
from app.models.doctor import Doctor, DoctorHospital
from app.models.hospital import Hospital
from app.models.medical_record import ChatbotConversation, ChatbotMessage
from app.models.user import User

logger = logging.getLogger("medicare_ai.ai")

MEDICAL_DISCLAIMER = (
    "Note: MediCare AI Assistant helps with healthcare navigation and appointment booking only. "
    "It does not diagnose conditions, prescribe medications, or replace professional medical advice."
)

EMERGENCY_KEYWORDS = {
    "chest pain",
    "heart attack",
    "cannot breathe",
    "can't breathe",
    "difficulty breathing",
    "shortness of breath",
    "stroke",
    "unconscious",
    "severe bleeding",
    "heavy bleeding",
    "suicide",
    "overdose",
    "seizure",
    "anaphylaxis",
}

SPECIALTY_KEYWORDS = {
    "Cardiology": ["heart", "chest", "blood pressure", "bp", "palpitation", "cardiac", "cholesterol"],
    "Dermatology": ["skin", "rash", "acne", "eczema", "itch", "hair", "nail", "allergy", "psoriasis"],
    "Orthopedics": ["bone", "joint", "knee", "back pain", "fracture", "spine", "shoulder", "muscle", "sprain"],
    "Pediatrics": ["child", "baby", "infant", "kid", "pediatric", "vaccination", "growth"],
    "Neurology": ["headache", "migraine", "dizzy", "dizziness", "nerve", "numbness", "memory", "tremor"],
    "ENT": ["ear", "nose", "throat", "sinus", "tonsil", "hearing", "voice"],
    "Ophthalmology": ["eye", "vision", "blurry", "glasses", "cataract", "red eye"],
    "General Medicine": ["fever", "cold", "cough", "flu", "fatigue", "checkup", "general", "stomach", "infection"],
    "Gynecology": ["women", "pregnancy", "period", "menstrual", "gynec", "pcos"],
    "Dentistry": ["tooth", "teeth", "gum", "dental", "cavity"],
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _detect_emergency(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in EMERGENCY_KEYWORDS)


def _detect_departments(text: str) -> List[str]:
    lower = text.lower()
    matched = []
    for dept, keywords in SPECIALTY_KEYWORDS.items():
        if dept.lower() in lower or any(kw in lower for kw in keywords):
            matched.append(dept)
    return matched


def _query_matching_resources(
    db: Session,
    department_names: List[str],
    hospital_id: Optional[int] = None,
    text: str = "",
) -> tuple[List[dict], List[dict]]:
    today = _utcnow().date()
    hosp_q = db.query(Hospital).filter(
        Hospital.deleted_at.is_(None), Hospital.status == "approved"
    )
    if hospital_id:
        hosp_q = hosp_q.filter(Hospital.id == hospital_id)
    hospitals = hosp_q.limit(6).all()

    hosp_list = [
        {
            "id": h.id,
            "name": h.name,
            "city": h.city,
            "address": h.address,
            "phone": h.phone,
        }
        for h in hospitals
    ]

    doc_q = (
        db.query(DoctorHospital)
        .join(Doctor, DoctorHospital.doctor_id == Doctor.id)
        .join(Hospital, DoctorHospital.hospital_id == Hospital.id)
        .outerjoin(Department, DoctorHospital.department_id == Department.id)
        .filter(
            Doctor.approval_status == "approved",
            Doctor.deleted_at.is_(None),
            Hospital.status == "approved",
            Hospital.deleted_at.is_(None),
            DoctorHospital.approval_status == "approved",
            DoctorHospital.deleted_at.is_(None),
        )
    )
    if hospital_id:
        doc_q = doc_q.filter(DoctorHospital.hospital_id == hospital_id)

    if department_names:
        all_assocs = doc_q.all()
        filtered = []
        lower_depts = [d.lower() for d in department_names]
        for a in all_assocs:
            spec = (a.doctor.specialization or "").lower()
            dname = (a.department.name if a.department else "").lower()
            if any(ld in spec or ld in dname for ld in lower_depts):
                filtered.append(a)
        assocs = filtered[:6]
    else:
        assocs = doc_q.limit(4).all()

    doctor_cards = []
    for a in assocs:
        doc = a.doctor
        hosp = a.hospital
        dept = a.department
        slots = (
            db.query(AppointmentSlot)
            .filter(
                AppointmentSlot.doctor_id == doc.id,
                AppointmentSlot.hospital_id == hosp.id,
                AppointmentSlot.is_booked.is_(False),
                AppointmentSlot.is_blocked.is_(False),
                AppointmentSlot.slot_date >= today,
            )
            .order_by(AppointmentSlot.slot_date.asc(), AppointmentSlot.start_time.asc())
            .limit(3)
            .all()
        )
        doctor_cards.append(
            {
                "doctor_id": doc.id,
                "doctor_name": doc.user.full_name if doc.user else "Doctor",
                "specialization": doc.specialization,
                "qualifications": doc.qualifications,
                "experience_years": doc.experience_years,
                "consultation_fee": float(
                    a.consultation_fee if a.consultation_fee is not None else doc.consultation_fee
                ),
                "hospital_id": hosp.id,
                "hospital_name": hosp.name,
                "hospital_city": hosp.city,
                "department_id": dept.id if dept else None,
                "department_name": dept.name if dept else doc.specialization,
                "available_slots": [
                    {
                        "slot_id": s.id,
                        "date": s.slot_date.isoformat(),
                        "start_time": s.start_time.strftime("%H:%M"),
                        "end_time": s.end_time.strftime("%H:%M"),
                    }
                    for s in slots
                ],
            }
        )
    return hosp_list, doctor_cards


async def _call_openai_compatible(prompt: str, context_summary: str) -> Optional[str]:
    if not settings.AI_API_KEY:
        return None
    system_prompt = (
        "You are MediCare AI Healthcare Navigation Assistant. Help users find hospitals, "
        "departments, doctors, and understand appointment booking. NEVER diagnose diseases, "
        "NEVER prescribe medication, and NEVER give emergency treatment advice (for emergencies, "
        "tell users to call local emergency services immediately). Keep responses concise and helpful.\n"
        f"Available platform context:\n{context_summary}"
    )
    url = settings.AI_API_BASE_URL.rstrip("/") + "/chat/completions"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {settings.AI_API_KEY}"},
                json={
                    "model": settings.AI_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.3,
                    "max_tokens": 350,
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
    except Exception as exc:
        logger.warning("External LLM API failed, falling back: %s", exc)
    return None


async def _call_ollama(prompt: str, context_summary: str) -> Optional[str]:
    system_prompt = (
        "You are MediCare AI Healthcare Navigation Assistant. Guide patients to hospitals, "
        "departments, doctors, and appointment booking. Never diagnose or prescribe.\n"
        f"Context:\n{context_summary}"
    )
    url = settings.OLLAMA_BASE_URL.rstrip("/") + "/api/generate"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": f"{system_prompt}\n\nUser: {prompt}\nAssistant:",
                    "stream": False,
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                return (data.get("response") or "").strip() or None
    except Exception as exc:
        logger.info("Ollama not reachable, using rule-based fallback: %s", exc)
    return None


def _rule_based_reply(
    db: Session,
    message: str,
    suggested_departments: List[str],
    hospitals: List[dict],
    doctors: List[dict],
    current_user: Optional[User],
) -> str:
    lower = message.lower()

    if any(g in lower for g in ["hello", "hi ", "hey", "good morning", "good evening"]) and len(lower) < 30:
        return (
            "Hello! Welcome to MediCare AI. I can help you discover partner hospitals, "
            "find the right medical specialty and doctors, check available appointment slots, "
            "or explain how to book and manage your visits. How can I assist you today?"
        )

    if "status" in lower or "my appointment" in lower:
        if current_user and current_user.patient_profile:
            appts = (
                db.query(Appointment)
                .filter(
                    Appointment.patient_id == current_user.patient_profile.id,
                    Appointment.deleted_at.is_(None),
                )
                .order_by(Appointment.appointment_date.desc())
                .limit(3)
                .all()
            )
            if appts:
                lines = [
                    f"- {a.appointment_code}: {a.doctor.user.full_name} at {a.hospital.name} on {a.appointment_date.isoformat()} ({a.start_time.strftime('%H:%M')}) — Status: {a.status.upper()}"
                    for a in appts
                ]
                return "Here are your most recent appointments:\n" + "\n".join(lines)
            return "You do not have any appointments yet. You can book one anytime from the 'Book Appointment' page."
        return (
            "To check your personal appointment status, please log in to your Patient Dashboard "
            "and open 'My Appointments'. Appointments can be Pending, Confirmed, Rescheduled, Completed, or Cancelled."
        )

    if "book" in lower or "how do i" in lower or "schedule" in lower:
        if not suggested_departments and not any(w in lower for w in ["hospital", "doctor", "skin", "heart", "bone", "eye", "fever"]):
            return (
                "Booking an appointment on MediCare AI takes just a few steps:\n"
                "1. Sign in to your Patient account.\n"
                "2. Open 'Book Appointment' (or click 'Book Appointment' on any doctor card).\n"
                "3. Choose your Hospital, Department, Doctor, Consultation Type (In-person or Online), Date, and an available Time Slot.\n"
                "4. Review your summary and confirm to receive your unique Appointment ID."
            )

    if suggested_departments:
        dept_str = ", ".join(suggested_departments)
        if doctors:
            return (
                f"Based on your query, you may want to explore the **{dept_str}** department. "
                f"I found {len(doctors)} approved specialist(s) across our partner hospitals with upcoming availability shown below. "
                f"You can click 'Book Appointment' on any doctor card to reserve a slot."
            )
        return (
            f"You may want to explore the **{dept_str}** department. "
            "Currently no matching open slots were found with that exact filter, so please browse our Hospitals & Doctors directory for more options."
        )

    if "hospital" in lower:
        if hospitals:
            names = ", ".join(f"{h['name']} ({h['city']})" for h in hospitals[:4])
            return (
                f"MediCare AI partners with multiple trusted hospitals including: {names}. "
                "You can explore their departments, facilities, and doctors below or from the Hospitals page."
            )

    if "prescri" in lower or "diagnos" in lower or "medicine" in lower or "pill" in lower:
        return (
            "I cannot diagnose medical conditions or recommend or prescribe medications. "
            "Please consult a qualified doctor through MediCare AI—you can search by department "
            "(such as General Medicine) and book an in-person or online consultation."
        )

    return (
        "I can help you navigate MediCare AI! Try asking things like:\n"
        "- \"I have a skin-related concern. Which doctor should I consult?\"\n"
        "- \"Find cardiologists with available slots\"\n"
        "- \"Which hospitals are available?\"\n"
        "- \"How do I book an appointment?\""
    )


async def handle_chat_query(
    db: Session,
    message: str,
    session_id: Optional[str] = None,
    hospital_id: Optional[int] = None,
    current_user: Optional[User] = None,
) -> Dict[str, Any]:
    sid = session_id or uuid.uuid4().hex
    conv = (
        db.query(ChatbotConversation)
        .filter(ChatbotConversation.session_id == sid)
        .first()
    )
    if not conv:
        conv = ChatbotConversation(
            session_id=sid,
            user_id=current_user.id if current_user else None,
            title=message[:80],
        )
        db.add(conv)
        db.flush()

    db.add(
        ChatbotMessage(
            conversation_id=conv.id,
            sender="user",
            message_text=message,
        )
    )

    is_emergency = _detect_emergency(message)
    if is_emergency:
        reply_text = (
            "URGENT SAFETY NOTICE: The symptoms you mentioned may indicate a medical emergency. "
            "Please contact your local emergency services (such as 112 / 108 / 911) immediately or "
            "visit the nearest hospital emergency department right away. Do not wait for a scheduled appointment."
        )
        provider_used = "safety_guard"
        suggested_departments = []
        hospitals, doctors = [], []
    else:
        suggested_departments = _detect_departments(message)
        hospitals, doctors = _query_matching_resources(
            db, suggested_departments, hospital_id=hospital_id, text=message
        )

        context_lines = [
            f"Hospitals: {', '.join(h['name'] + ' (' + h['city'] + ')' for h in hospitals)}",
            f"Suggested departments: {', '.join(suggested_departments) or 'General'}",
            f"Matching doctors: {', '.join(d['doctor_name'] + ' - ' + d['specialization'] + ' @ ' + d['hospital_name'] for d in doctors)}",
        ]
        context_summary = "\n".join(context_lines)

        provider_used = "rule_based"
        reply_text: Optional[str] = None

        pref = settings.AI_PROVIDER.lower().strip()
        if pref == "openai_compatible":
            reply_text = await _call_openai_compatible(message, context_summary)
            if reply_text:
                provider_used = "openai_compatible"
        elif pref == "ollama":
            reply_text = await _call_ollama(message, context_summary)
            if reply_text:
                provider_used = "ollama"

        if not reply_text:
            reply_text = _rule_based_reply(
                db, message, suggested_departments, hospitals, doctors, current_user
            )
            provider_used = "rule_based"

    payload = {
        "is_emergency": is_emergency,
        "suggested_departments": suggested_departments,
        "doctors": doctors,
        "hospitals": hospitals,
    }

    now = _utcnow()
    db.add(
        ChatbotMessage(
            conversation_id=conv.id,
            sender="assistant",
            message_text=reply_text,
            structured_payload=payload,
            provider_used=provider_used,
        )
    )
    db.commit()

    return {
        "session_id": sid,
        "reply": reply_text,
        "provider_used": provider_used,
        "is_emergency": is_emergency,
        "suggested_departments": suggested_departments,
        "doctors": doctors,
        "hospitals": hospitals,
        "disclaimer": MEDICAL_DISCLAIMER,
        "created_at": now,
    }
