from datetime import datetime, timezone
import math
import os
import secrets
from typing import Dict, List, Optional, Set

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    UserRole,
    enforce_hospital_access,
    get_current_user,
    get_hospital_admin_hospital_id,
    get_optional_user,
    require_roles,
)
from app.models.appointment import Appointment
from app.models.clinical_extras import (
    HospitalBed,
    LabBooking,
    LabTest,
    Medicine,
    PharmacyOrder,
    PharmacyOrderItem,
)
from app.models.department import Department
from app.models.hospital import Hospital
from app.models.medical_record import MedicalDocument
from app.models.user import User
from app.schemas.clinical_extras import (
    BedUpdateRequest,
    BedUpsertRequest,
    LabBookingCreateRequest,
    LabBookingStatusUpdate,
    LabTestCreateRequest,
    MedicineCreateRequest,
    PharmacyOrderCreateRequest,
    PharmacyOrderStatusUpdate,
    ReportExplainRequest,
    ReportExplainResponse,
)
from app.services.medical_record_service import authorize_patient_record_access
from app.services.notification_service import create_and_dispatch_notification
from app.services.report_explainer_service import (
    explain_medical_report,
    extract_text_from_stored_document,
)
from app.utils.audit import write_audit_log
from app.utils.file_storage import save_medical_document

router = APIRouter(tags=["Clinical Extensions"])


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------
# 1. AI MEDICAL REPORT EXPLAINER
# ---------------------------------------------------------
@router.post("/api/report-explainer/explain", response_model=ReportExplainResponse)
async def api_explain_report(
    payload: ReportExplainRequest,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    text = (payload.report_text or "").strip()
    if payload.document_id:
        if not current_user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Please log in to explain an uploaded medical document.",
            )
        doc = (
            db.query(MedicalDocument)
            .filter(MedicalDocument.id == payload.document_id, MedicalDocument.deleted_at.is_(None))
            .first()
        )
        if not doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        authorize_patient_record_access(db, current_user, doc.patient_id, "AI_EXPLAIN_DOCUMENT")
        extracted = extract_text_from_stored_document(doc.stored_path, doc.mime_type)
        text = f"{doc.title}\n{doc.notes or ''}\n{extracted}".strip()

    if not text or len(text) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please paste report text or select a readable document to explain.",
        )

    result = await explain_medical_report(text)
    write_audit_log(
        db,
        action="AI_REPORT_EXPLAINED",
        resource_type="report_explainer",
        resource_id=str(payload.document_id) if payload.document_id else "text",
        actor_user_id=current_user.id if current_user else None,
        actor_role=current_user.role if current_user else "guest",
        details={"terms_matched": len(result.get("key_terms", []))},
    )
    db.commit()
    return result


# ---------------------------------------------------------
# 2. ONLINE VIDEO & AUDIO CONSULTATION (WebRTC Signaling)
# ---------------------------------------------------------
class TeleconsultSignalingManager:
    def __init__(self) -> None:
        self.rooms: Dict[int, Set[WebSocket]] = {}

    async def connect(self, appointment_id: int, ws: WebSocket) -> None:
        await ws.accept()
        self.rooms.setdefault(appointment_id, set()).add(ws)

    def disconnect(self, appointment_id: int, ws: WebSocket) -> None:
        if appointment_id in self.rooms:
            self.rooms[appointment_id].discard(ws)

    async def relay(self, appointment_id: int, sender: WebSocket, data: dict) -> None:
        for ws in list(self.rooms.get(appointment_id, set())):
            if ws is not sender:
                try:
                    await ws.send_json(data)
                except Exception:
                    self.disconnect(appointment_id, ws)


teleconsult_manager = TeleconsultSignalingManager()


@router.get("/api/teleconsult/sessions/{appointment_id}")
def api_get_teleconsult_session(
    appointment_id: int,
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.DOCTOR)),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or appt.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile or appt.doctor_id != current_user.doctor_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    write_audit_log(
        db,
        action="TELECONSULT_SESSION_OPENED",
        resource_type="appointment",
        resource_id=str(appt.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=appt.hospital_id,
        details={"appointment_code": appt.appointment_code, "consultation_type": appt.consultation_type},
    )
    db.commit()

    return {
        "appointment_id": appt.id,
        "appointment_code": appt.appointment_code,
        "room_code": f"VID-{appt.appointment_code}",
        "consultation_type": appt.consultation_type,
        "status": appt.status,
        "appointment_date": appt.appointment_date.isoformat(),
        "start_time": appt.start_time.strftime("%H:%M"),
        "hospital_name": appt.hospital.name if appt.hospital else "",
        "doctor_name": appt.doctor.user.full_name if appt.doctor and appt.doctor.user else "",
        "doctor_specialization": appt.doctor.specialization if appt.doctor else "",
        "patient_name": appt.patient.user.full_name if appt.patient and appt.patient.user else "",
        "participant_role": current_user.role,
    }


@router.websocket("/ws/consult/{appointment_id}")
async def ws_teleconsult_room(websocket: WebSocket, appointment_id: int):
    await teleconsult_manager.connect(appointment_id, websocket)
    try:
        while True:
            payload = await websocket.receive_json()
            await teleconsult_manager.relay(appointment_id, websocket, payload)
    except WebSocketDisconnect:
        teleconsult_manager.disconnect(appointment_id, websocket)
    except Exception:
        teleconsult_manager.disconnect(appointment_id, websocket)


# ---------------------------------------------------------
# 3. HOSPITAL BED AVAILABILITY MANAGEMENT
# ---------------------------------------------------------
@router.get("/api/beds")
def api_list_hospital_beds(
    hospital_id: Optional[int] = Query(default=None),
    city: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    hq = db.query(Hospital).filter(
        Hospital.deleted_at.is_(None), Hospital.status == "approved"
    )
    if hospital_id:
        hq = hq.filter(Hospital.id == hospital_id)
    if city:
        hq = hq.filter(Hospital.city.ilike(f"%{city.strip()}%"))

    hospitals = hq.order_by(Hospital.name.asc()).all()
    summaries = []
    wards = []

    for h in hospitals:
        h_beds = db.query(HospitalBed).filter(HospitalBed.hospital_id == h.id).all()
        gen_avail = sum(b.available_beds for b in h_beds if b.bed_category == "general")
        gen_occ = sum(b.occupied_beds for b in h_beds if b.bed_category == "general")
        gen_res = sum(b.reserved_beds for b in h_beds if b.bed_category == "general")
        gen_tot = sum(b.total_beds for b in h_beds if b.bed_category == "general")

        icu_avail = sum(b.available_beds for b in h_beds if b.bed_category == "icu")
        icu_occ = sum(b.occupied_beds for b in h_beds if b.bed_category == "icu")
        icu_res = sum(b.reserved_beds for b in h_beds if b.bed_category == "icu")
        icu_tot = sum(b.total_beds for b in h_beds if b.bed_category == "icu")

        summaries.append(
            {
                "hospital_id": h.id,
                "hospital_name": h.name,
                "city": h.city,
                "general_available": gen_avail,
                "general_occupied": gen_occ,
                "general_reserved": gen_res,
                "general_total": gen_tot,
                "icu_available": icu_avail,
                "icu_occupied": icu_occ,
                "icu_reserved": icu_res,
                "icu_total": icu_tot,
            }
        )
        for b in h_beds:
            wards.append(
                {
                    "id": b.id,
                    "hospital_id": h.id,
                    "hospital_name": h.name,
                    "department_id": b.department_id,
                    "department_name": b.department.name if b.department else "General / Hospital-Wide",
                    "ward_name": b.ward_name,
                    "bed_category": b.bed_category,
                    "total_beds": b.total_beds,
                    "available_beds": b.available_beds,
                    "occupied_beds": b.occupied_beds,
                    "reserved_beds": b.reserved_beds,
                    "updated_at": b.updated_at,
                }
            )

    return {"hospital_summaries": summaries, "department_wards": wards}


@router.post("/api/beds", status_code=status.HTTP_201_CREATED)
def api_create_bed_ward(
    payload: BedUpsertRequest,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    enforce_hospital_access(db, current_user, payload.hospital_id)
    if payload.available_beds + payload.occupied_beds + payload.reserved_beds > payload.total_beds:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Available + occupied + reserved beds cannot exceed total beds.",
        )

    bed = HospitalBed(
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        ward_name=payload.ward_name.strip(),
        bed_category=payload.bed_category,
        total_beds=payload.total_beds,
        available_beds=payload.available_beds,
        occupied_beds=payload.occupied_beds,
        reserved_beds=payload.reserved_beds,
        updated_by=current_user.id,
    )
    db.add(bed)
    write_audit_log(
        db,
        action="BED_WARD_CREATED",
        resource_type="hospital_bed",
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=payload.hospital_id,
    )
    db.commit()
    db.refresh(bed)
    return {"id": bed.id, "ward_name": bed.ward_name, "available_beds": bed.available_beds}


@router.put("/api/beds/{bed_id}")
def api_update_bed_ward(
    bed_id: int,
    payload: BedUpdateRequest,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    bed = db.query(HospitalBed).filter(HospitalBed.id == bed_id).first()
    if not bed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bed ward record not found.")
    enforce_hospital_access(db, current_user, bed.hospital_id)

    total = payload.total_beds if payload.total_beds is not None else bed.total_beds
    if payload.available_beds + payload.occupied_beds + payload.reserved_beds > total:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Available + occupied + reserved beds cannot exceed total beds.",
        )

    bed.total_beds = total
    bed.available_beds = payload.available_beds
    bed.occupied_beds = payload.occupied_beds
    bed.reserved_beds = payload.reserved_beds
    bed.updated_by = current_user.id

    write_audit_log(
        db,
        action="BED_AVAILABILITY_UPDATED",
        resource_type="hospital_bed",
        resource_id=str(bed.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=bed.hospital_id,
        details={"available": bed.available_beds, "occupied": bed.occupied_beds, "reserved": bed.reserved_beds},
    )
    db.commit()
    db.refresh(bed)
    return {
        "id": bed.id,
        "ward_name": bed.ward_name,
        "bed_category": bed.bed_category,
        "total_beds": bed.total_beds,
        "available_beds": bed.available_beds,
        "occupied_beds": bed.occupied_beds,
        "reserved_beds": bed.reserved_beds,
    }


# ---------------------------------------------------------
# 4. ONLINE PHARMACY INTEGRATION
# ---------------------------------------------------------
@router.get("/api/pharmacy/medicines")
def api_list_medicines(
    search: Optional[str] = Query(default=None),
    hospital_id: Optional[int] = Query(default=None),
    available_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    q = db.query(Medicine).join(Hospital, Medicine.hospital_id == Hospital.id).filter(
        Hospital.status == "approved", Hospital.deleted_at.is_(None)
    )
    if hospital_id:
        q = q.filter(Medicine.hospital_id == hospital_id)
    if search:
        t = f"%{search.strip()}%"
        q = q.filter((Medicine.name.ilike(t)) | (Medicine.generic_name.ilike(t)) | (Medicine.category.ilike(t)))
    if available_only:
        q = q.filter(Medicine.is_available.is_(True), Medicine.stock_quantity > 0)

    meds = q.order_by(Medicine.name.asc()).all()
    return [
        {
            "id": m.id,
            "hospital_id": m.hospital_id,
            "hospital_name": m.hospital.name if m.hospital else "",
            "name": m.name,
            "generic_name": m.generic_name,
            "category": m.category,
            "dosage_form": m.dosage_form,
            "unit_price": float(m.unit_price),
            "stock_quantity": m.stock_quantity,
            "requires_prescription": m.requires_prescription,
            "is_available": m.is_available and m.stock_quantity > 0,
        }
        for m in meds
    ]


@router.post("/api/pharmacy/medicines", status_code=status.HTTP_201_CREATED)
def api_add_medicine(
    payload: MedicineCreateRequest,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    hid = payload.hospital_id
    if current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hid = get_hospital_admin_hospital_id(db, current_user)
    elif not hid:
        raise HTTPException(status_code=400, detail="hospital_id is required.")

    med = Medicine(
        hospital_id=hid,
        name=payload.name.strip(),
        generic_name=payload.generic_name,
        category=payload.category,
        dosage_form=payload.dosage_form,
        unit_price=payload.unit_price,
        stock_quantity=payload.stock_quantity,
        requires_prescription=payload.requires_prescription,
        is_available=payload.stock_quantity > 0,
    )
    db.add(med)
    db.commit()
    db.refresh(med)
    return {"id": med.id, "name": med.name, "stock_quantity": med.stock_quantity}


@router.post("/api/pharmacy/orders", status_code=status.HTTP_201_CREATED)
def api_create_pharmacy_order(
    payload: PharmacyOrderCreateRequest,
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    if not current_user.patient_profile:
        raise HTTPException(status_code=400, detail="Patient profile not found.")
    hosp = db.query(Hospital).filter(Hospital.id == payload.hospital_id, Hospital.status == "approved").first()
    if not hosp:
        raise HTTPException(status_code=404, detail="Hospital pharmacy not found.")

    total = 0.0
    order = PharmacyOrder(
        order_code=f"PH-{_utcnow().year}-{secrets.token_hex(3).upper()}",
        patient_id=current_user.patient_profile.id,
        hospital_id=hosp.id,
        prescription_id=payload.prescription_id,
        delivery_address=payload.delivery_address.strip(),
        contact_phone=payload.contact_phone.strip(),
        status="pending",
        notes=payload.notes,
        total_amount=0,
    )
    db.add(order)
    db.flush()

    for item in payload.items:
        med = (
            db.query(Medicine)
            .filter(Medicine.id == item.medicine_id, Medicine.hospital_id == hosp.id)
            .first()
        )
        if not med:
            db.rollback()
            raise HTTPException(status_code=404, detail=f"Medicine #{item.medicine_id} not available at this hospital.")
        if med.stock_quantity < item.quantity:
            db.rollback()
            raise HTTPException(status_code=409, detail=f"Insufficient stock for {med.name}.")

        med.stock_quantity -= item.quantity
        med.is_available = med.stock_quantity > 0
        sub = float(med.unit_price) * item.quantity
        total += sub
        db.add(
            PharmacyOrderItem(
                order_id=order.id,
                medicine_id=med.id,
                medicine_name=med.name,
                quantity=item.quantity,
                unit_price=med.unit_price,
                subtotal=sub,
            )
        )

    order.total_amount = round(total, 2)
    create_and_dispatch_notification(
        db,
        user_id=current_user.id,
        notification_type="pharmacy_order",
        title="Pharmacy Order Submitted",
        message=f"Your pharmacy order {order.order_code} from {hosp.name} (Total: Rs.{order.total_amount}) has been placed.",
        hospital_id=hosp.id,
    )
    write_audit_log(
        db,
        action="PHARMACY_ORDER_CREATED",
        resource_type="pharmacy_order",
        resource_id=str(order.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=hosp.id,
        details={"order_code": order.order_code, "total_amount": float(order.total_amount)},
    )
    db.commit()
    db.refresh(order)
    return _serialize_pharmacy_order(order)


@router.get("/api/pharmacy/orders")
def api_list_pharmacy_orders(
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    q = db.query(PharmacyOrder)
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        q = q.filter(PharmacyOrder.patient_id == current_user.patient_profile.id)
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hid = get_hospital_admin_hospital_id(db, current_user)
        q = q.filter(PharmacyOrder.hospital_id == hid)

    orders = q.order_by(PharmacyOrder.created_at.desc()).all()
    return [_serialize_pharmacy_order(o) for o in orders]


@router.patch("/api/pharmacy/orders/{order_id}/status")
def api_update_pharmacy_order_status(
    order_id: int,
    payload: PharmacyOrderStatusUpdate,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN, UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    order = db.query(PharmacyOrder).filter(PharmacyOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Pharmacy order not found.")

    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or order.patient_id != current_user.patient_profile.id or payload.status != "cancelled":
            raise HTTPException(status_code=403, detail="Access denied.")
    else:
        enforce_hospital_access(db, current_user, order.hospital_id)

    order.status = payload.status
    if order.patient and order.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=order.patient.user_id,
            notification_type="pharmacy_order",
            title=f"Pharmacy Order {payload.status.title()}",
            message=f"Your pharmacy order {order.order_code} is now {payload.status}.",
            hospital_id=order.hospital_id,
        )
    write_audit_log(
        db,
        action="PHARMACY_ORDER_STATUS_UPDATED",
        resource_type="pharmacy_order",
        resource_id=str(order.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=order.hospital_id,
        details={"order_code": order.order_code, "status": payload.status},
    )
    db.commit()
    db.refresh(order)
    return _serialize_pharmacy_order(order)


def _serialize_pharmacy_order(o: PharmacyOrder) -> dict:
    return {
        "id": o.id,
        "order_code": o.order_code,
        "patient_id": o.patient_id,
        "patient_name": o.patient.user.full_name if o.patient and o.patient.user else "",
        "hospital_id": o.hospital_id,
        "hospital_name": o.hospital.name if o.hospital else "",
        "prescription_id": o.prescription_id,
        "delivery_address": o.delivery_address,
        "contact_phone": o.contact_phone,
        "total_amount": float(o.total_amount),
        "status": o.status,
        "notes": o.notes,
        "created_at": o.created_at,
        "items": [
            {
                "medicine_id": it.medicine_id,
                "medicine_name": it.medicine_name,
                "quantity": it.quantity,
                "unit_price": float(it.unit_price),
                "subtotal": float(it.subtotal),
            }
            for it in o.items
        ],
    }


# ---------------------------------------------------------
# 5. LABORATORY TEST BOOKING & REPORTS
# ---------------------------------------------------------
@router.get("/api/labs/tests")
def api_list_lab_tests(
    hospital_id: Optional[int] = Query(default=None),
    category: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(LabTest).join(Hospital, LabTest.hospital_id == Hospital.id).filter(
        LabTest.is_active.is_(True), Hospital.status == "approved", Hospital.deleted_at.is_(None)
    )
    if hospital_id:
        q = q.filter(LabTest.hospital_id == hospital_id)
    if category:
        q = q.filter(LabTest.category.ilike(f"%{category.strip()}%"))
    if search:
        t = f"%{search.strip()}%"
        q = q.filter((LabTest.name.ilike(t)) | (LabTest.description.ilike(t)))

    return [
        {
            "id": t.id,
            "hospital_id": t.hospital_id,
            "hospital_name": t.hospital.name if t.hospital else "",
            "hospital_city": t.hospital.city if t.hospital else "",
            "name": t.name,
            "category": t.category,
            "description": t.description,
            "preparation_instructions": t.preparation_instructions,
            "turnaround_hours": t.turnaround_hours,
            "price": float(t.price),
        }
        for t in q.order_by(LabTest.name.asc()).all()
    ]


@router.post("/api/labs/tests", status_code=status.HTTP_201_CREATED)
def api_create_lab_test(
    payload: LabTestCreateRequest,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    hid = payload.hospital_id
    if current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hid = get_hospital_admin_hospital_id(db, current_user)
    elif not hid:
        raise HTTPException(status_code=400, detail="hospital_id is required.")

    test = LabTest(
        hospital_id=hid,
        name=payload.name.strip(),
        category=payload.category,
        description=payload.description,
        preparation_instructions=payload.preparation_instructions,
        turnaround_hours=payload.turnaround_hours,
        price=payload.price,
    )
    db.add(test)
    db.commit()
    db.refresh(test)
    return {"id": test.id, "name": test.name, "price": float(test.price)}


@router.post("/api/labs/bookings", status_code=status.HTTP_201_CREATED)
def api_create_lab_booking(
    payload: LabBookingCreateRequest,
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    if not current_user.patient_profile:
        raise HTTPException(status_code=400, detail="Patient profile not found.")
    test = db.query(LabTest).filter(
        LabTest.id == payload.lab_test_id, LabTest.hospital_id == payload.hospital_id, LabTest.is_active.is_(True)
    ).first()
    if not test:
        raise HTTPException(status_code=404, detail="Lab test not found at the selected hospital.")

    booking = LabBooking(
        booking_code=f"LAB-{_utcnow().year}-{secrets.token_hex(3).upper()}",
        patient_id=current_user.patient_profile.id,
        hospital_id=payload.hospital_id,
        lab_test_id=test.id,
        appointment_date=payload.appointment_date,
        time_slot=payload.time_slot,
        status="booked",
        notes=payload.notes,
    )
    db.add(booking)
    create_and_dispatch_notification(
        db,
        user_id=current_user.id,
        notification_type="lab_booking",
        title="Laboratory Test Booked",
        message=f"Lab test '{test.name}' ({booking.booking_code}) booked for {booking.appointment_date.isoformat()} ({booking.time_slot}).",
        hospital_id=payload.hospital_id,
    )
    write_audit_log(
        db,
        action="LAB_BOOKING_CREATED",
        resource_type="lab_booking",
        resource_id=str(booking.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=payload.hospital_id,
        details={"booking_code": booking.booking_code, "test_name": test.name},
    )
    db.commit()
    db.refresh(booking)
    return _serialize_lab_booking(booking)


@router.get("/api/labs/bookings")
def api_list_lab_bookings(
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    q = db.query(LabBooking)
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile:
            return []
        q = q.filter(LabBooking.patient_id == current_user.patient_profile.id)
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hid = get_hospital_admin_hospital_id(db, current_user)
        q = q.filter(LabBooking.hospital_id == hid)

    return [_serialize_lab_booking(b) for b in q.order_by(LabBooking.created_at.desc()).all()]


@router.patch("/api/labs/bookings/{booking_id}/status")
def api_update_lab_booking_status(
    booking_id: int,
    payload: LabBookingStatusUpdate,
    current_user: User = Depends(require_roles(UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    b = db.query(LabBooking).filter(LabBooking.id == booking_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Lab booking not found.")
    enforce_hospital_access(db, current_user, b.hospital_id)
    b.status = payload.status
    if b.patient and b.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=b.patient.user_id,
            notification_type="lab_status",
            title=f"Lab Status: {payload.status.replace('_', ' ').title()}",
            message=f"Your lab test {b.booking_code} status is now {payload.status.replace('_', ' ')}.",
            hospital_id=b.hospital_id,
        )
    write_audit_log(
        db,
        action="LAB_STATUS_UPDATED",
        resource_type="lab_booking",
        resource_id=str(b.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=b.hospital_id,
        details={"booking_code": b.booking_code, "status": payload.status},
    )
    db.commit()
    db.refresh(b)
    return _serialize_lab_booking(b)


@router.post("/api/labs/bookings/{booking_id}/report")
async def api_upload_lab_report(
    booking_id: int,
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles(UserRole.PATIENT, UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)),
    db: Session = Depends(get_db),
):
    b = db.query(LabBooking).filter(LabBooking.id == booking_id).first()
    if not b:
        raise HTTPException(status_code=404, detail="Lab booking not found.")
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or b.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=403, detail="Access denied.")
    else:
        enforce_hospital_access(db, current_user, b.hospital_id)

    safe_name, stored_path, mime, _size = await save_medical_document(file, b.patient_id)
    b.report_file_name = safe_name
    b.report_stored_path = stored_path
    b.report_mime_type = mime
    b.status = "report_ready"
    if b.patient and b.patient.user:
        create_and_dispatch_notification(
            db,
            user_id=b.patient.user_id,
            notification_type="lab_report_ready",
            title="Lab Report Ready",
            message=f"Your laboratory report for {b.booking_code} is now ready to download.",
            hospital_id=b.hospital_id,
        )
    write_audit_log(
        db,
        action="LAB_REPORT_UPLOADED",
        resource_type="lab_booking",
        resource_id=str(b.id),
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        hospital_id=b.hospital_id,
        details={"booking_code": b.booking_code, "file_name": safe_name},
    )
    db.commit()
    db.refresh(b)
    return _serialize_lab_booking(b)


@router.get("/api/labs/bookings/{booking_id}/report/download")
def api_download_lab_report(
    booking_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = db.query(LabBooking).filter(LabBooking.id == booking_id).first()
    if not b or not b.report_stored_path:
        raise HTTPException(status_code=404, detail="Lab report not uploaded yet.")
    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or b.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=403, detail="Access denied.")
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        enforce_hospital_access(db, current_user, b.hospital_id)
    elif current_user.role != UserRole.PLATFORM_ADMIN.value:
        raise HTTPException(status_code=403, detail="Access denied.")

    if not os.path.exists(b.report_stored_path):
        raise HTTPException(status_code=404, detail="Stored report file missing.")

    return FileResponse(
        path=b.report_stored_path,
        media_type=b.report_mime_type or "application/octet-stream",
        filename=b.report_file_name or f"{b.booking_code}_report",
    )


def _serialize_lab_booking(b: LabBooking) -> dict:
    return {
        "id": b.id,
        "booking_code": b.booking_code,
        "patient_id": b.patient_id,
        "patient_name": b.patient.user.full_name if b.patient and b.patient.user else "",
        "hospital_id": b.hospital_id,
        "hospital_name": b.hospital.name if b.hospital else "",
        "lab_test_id": b.lab_test_id,
        "lab_test_name": b.lab_test.name if b.lab_test else "",
        "price": float(b.lab_test.price) if b.lab_test else 0,
        "appointment_date": b.appointment_date.isoformat(),
        "time_slot": b.time_slot,
        "status": b.status,
        "notes": b.notes,
        "has_report": bool(b.report_stored_path),
        "report_file_name": b.report_file_name,
        "created_at": b.created_at,
    }


# ---------------------------------------------------------
# 6. EMERGENCY ASSISTANCE MODULE
# ---------------------------------------------------------
def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return round(2 * r * math.asin(math.sqrt(a)), 1)


@router.get("/api/emergency/hospitals")
def api_emergency_hospitals(
    city: Optional[str] = Query(default=None),
    lat: Optional[float] = Query(default=None),
    lng: Optional[float] = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(Hospital).filter(
        Hospital.deleted_at.is_(None),
        Hospital.status == "approved",
        Hospital.has_emergency_dept.is_(True),
    )
    if city:
        q = q.filter(Hospital.city.ilike(f"%{city.strip()}%"))

    results = []
    for h in q.all():
        beds = db.query(HospitalBed).filter(HospitalBed.hospital_id == h.id).all()
        icu_avail = sum(b.available_beds for b in beds if b.bed_category == "icu")
        gen_avail = sum(b.available_beds for b in beds if b.bed_category == "general")
        dist = None
        if lat is not None and lng is not None and h.latitude is not None and h.longitude is not None:
            dist = _haversine_km(lat, lng, h.latitude, h.longitude)

        results.append(
            {
                "id": h.id,
                "name": h.name,
                "city": h.city,
                "state": h.state,
                "address": h.address,
                "phone": h.phone,
                "emergency_phone": h.emergency_phone or h.phone,
                "operating_hours": h.operating_hours or {"Emergency": "24/7"},
                "facilities": h.facilities or [],
                "icu_beds_available": icu_avail,
                "general_beds_available": gen_avail,
                "distance_km": dist,
            }
        )

    if lat is not None and lng is not None:
        results.sort(key=lambda x: (x["distance_km"] is None, x["distance_km"] or 99999))
    else:
        results.sort(key=lambda x: -x["icu_beds_available"])

    return {
        "national_emergency_numbers": [
            {"label": "National Emergency Helpline", "number": "112"},
            {"label": "Ambulance / Medical Emergency", "number": "108"},
            {"label": "Health Helpline / Ambulance", "number": "102"},
        ],
        "urgent_guidance": (
            "If you or someone nearby is experiencing chest pain, difficulty breathing, sudden weakness or "
            "slurred speech, severe bleeding, seizures, or loss of consciousness, call 112 / 108 immediately "
            "or proceed directly to the nearest hospital Emergency Department."
        ),
        "hospitals": results,
    }
