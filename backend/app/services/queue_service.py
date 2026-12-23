from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, WebSocket, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.queue import QueueToken
from app.services.notification_service import create_and_dispatch_notification
from app.utils.audit import write_audit_log

AVG_CONSULT_MINUTES = 12


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class QueueConnectionManager:
    """In-memory WebSocket connection manager scoped per (hospital_id, doctor_id)."""

    def __init__(self) -> None:
        self.active: Dict[Tuple[int, int], Set[WebSocket]] = {}

    async def connect(self, hospital_id: int, doctor_id: int, ws: WebSocket) -> None:
        await ws.accept()
        key = (hospital_id, doctor_id)
        self.active.setdefault(key, set()).add(ws)

    def disconnect(self, hospital_id: int, doctor_id: int, ws: WebSocket) -> None:
        key = (hospital_id, doctor_id)
        if key in self.active:
            self.active[key].discard(ws)

    async def broadcast(self, hospital_id: int, doctor_id: int, payload: dict) -> None:
        key = (hospital_id, doctor_id)
        dead: List[WebSocket] = []
        for ws in list(self.active.get(key, set())):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(hospital_id, doctor_id, ws)


queue_ws_manager = QueueConnectionManager()


def recalculate_queue_positions(
    db: Session, hospital_id: int, doctor_id: int, queue_date: date
) -> Optional[str]:
    """Recalculate waiting positions and estimated wait times for a doctor's queue."""
    tokens = (
        db.query(QueueToken)
        .filter(
            QueueToken.hospital_id == hospital_id,
            QueueToken.doctor_id == doctor_id,
            QueueToken.queue_date == queue_date,
        )
        .order_by(QueueToken.token_sequence.asc())
        .all()
    )

    serving_token: Optional[str] = None
    for t in tokens:
        if t.status in ("in_consultation", "called"):
            serving_token = t.token_number

    pos = 1
    for t in tokens:
        if t.status == "waiting":
            t.position = pos
            t.estimated_wait_minutes = pos * AVG_CONSULT_MINUTES
            pos += 1
        elif t.status in ("called", "in_consultation"):
            t.position = 0
            t.estimated_wait_minutes = 0
        else:
            t.position = 0
            t.estimated_wait_minutes = 0

    return serving_token


def serialize_queue_token(
    db: Session, token: QueueToken, currently_serving: Optional[str] = None
) -> dict:
    if currently_serving is None:
        serving = (
            db.query(QueueToken)
            .filter(
                QueueToken.hospital_id == token.hospital_id,
                QueueToken.doctor_id == token.doctor_id,
                QueueToken.queue_date == token.queue_date,
                QueueToken.status.in_(["in_consultation", "called"]),
            )
            .order_by(QueueToken.token_sequence.asc())
            .first()
        )
        currently_serving = serving.token_number if serving else None

    return {
        "id": token.id,
        "token_number": token.token_number,
        "token_sequence": token.token_sequence,
        "hospital_id": token.hospital_id,
        "hospital_name": token.hospital.name if token.hospital else "",
        "doctor_id": token.doctor_id,
        "doctor_name": token.doctor.user.full_name if token.doctor and token.doctor.user else "",
        "appointment_id": token.appointment_id,
        "appointment_code": token.appointment.appointment_code if token.appointment else "",
        "patient_id": token.patient_id,
        "patient_name": token.patient.user.full_name if token.patient and token.patient.user else "",
        "queue_date": token.queue_date,
        "status": token.status,
        "position": token.position,
        "estimated_wait_minutes": token.estimated_wait_minutes,
        "wait_time_label": "Estimated waiting time (approximate)",
        "currently_serving_token": currently_serving,
        "called_at": token.called_at,
        "consultation_started_at": token.consultation_started_at,
        "completed_at": token.completed_at,
    }


def check_in_appointment(db: Session, appointment_id: int, actor_user_id: int) -> QueueToken:
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found.",
        )

    if appt.status not in ("confirmed", "rescheduled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot check in an appointment with status '{appt.status}'.",
        )

    existing = (
        db.query(QueueToken)
        .filter(QueueToken.appointment_id == appointment_id)
        .first()
    )
    if existing:
        return existing

    q_date = appt.appointment_date
    max_seq = (
        db.query(func.max(QueueToken.token_sequence))
        .filter(
            QueueToken.hospital_id == appt.hospital_id,
            QueueToken.doctor_id == appt.doctor_id,
            QueueToken.queue_date == q_date,
        )
        .scalar()
        or 0
    )
    next_seq = max_seq + 1
    token_code = f"Q-H{appt.hospital_id}D{appt.doctor_id}-{next_seq:03d}"

    token = QueueToken(
        token_number=token_code,
        token_sequence=next_seq,
        hospital_id=appt.hospital_id,
        doctor_id=appt.doctor_id,
        appointment_id=appt.id,
        patient_id=appt.patient_id,
        queue_date=q_date,
        status="waiting",
    )
    db.add(token)
    db.flush()
    recalculate_queue_positions(db, appt.hospital_id, appt.doctor_id, q_date)

    if appt.patient:
        create_and_dispatch_notification(
            db,
            user_id=appt.patient.user_id,
            notification_type="queue_update",
            title="Queue Token Issued",
            message=(
                f"You are checked in for appointment {appt.appointment_code}. "
                f"Your queue token is {token.token_number} (Position #{token.position}, "
                f"estimated wait ~{token.estimated_wait_minutes} mins)."
            ),
            hospital_id=appt.hospital_id,
            appointment_id=appt.id,
        )

    db.commit()
    db.refresh(token)
    write_audit_log(
        db,
        action="QUEUE_CHECK_IN",
        resource_type="queue_token",
        resource_id=str(token.id),
        actor_user_id=actor_user_id,
        hospital_id=token.hospital_id,
        details={"token_number": token.token_number, "appointment_id": appt.id},
    )
    db.commit()
    return token


def update_queue_token_status(
    db: Session, token_id: int, new_status: str
) -> QueueToken:
    token = db.query(QueueToken).filter(QueueToken.id == token_id).first()
    if not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue token not found.")

    now = _utcnow()
    token.status = new_status
    if new_status == "called":
        token.called_at = now
    elif new_status == "in_consultation":
        token.consultation_started_at = now
    elif new_status == "completed":
        token.completed_at = now
        if token.appointment:
            token.appointment.status = "completed"
            token.appointment.completed_at = now
    elif new_status == "cancelled":
        token.completed_at = now

    recalculate_queue_positions(db, token.hospital_id, token.doctor_id, token.queue_date)

    if token.patient:
        status_label = new_status.replace("_", " ").title()
        create_and_dispatch_notification(
            db,
            user_id=token.patient.user_id,
            notification_type="queue_update",
            title=f"Queue Status: {status_label}",
            message=f"Queue token {token.token_number} status updated to {status_label}.",
            hospital_id=token.hospital_id,
            appointment_id=token.appointment_id,
        )

    write_audit_log(
        db,
        action="QUEUE_STATUS_UPDATED",
        resource_type="queue_token",
        resource_id=str(token.id),
        hospital_id=token.hospital_id,
        details={"token_number": token.token_number, "status": new_status},
    )
    db.commit()
    db.refresh(token)
    return token


def call_next_patient_in_queue(
    db: Session, hospital_id: int, doctor_id: int, queue_date: date
) -> QueueToken:
    # Complete any currently 'called' that wasn't started? No, only call next 'waiting'
    next_token = (
        db.query(QueueToken)
        .filter(
            QueueToken.hospital_id == hospital_id,
            QueueToken.doctor_id == doctor_id,
            QueueToken.queue_date == queue_date,
            QueueToken.status == "waiting",
        )
        .order_by(QueueToken.token_sequence.asc())
        .first()
    )
    if not next_token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No waiting patients remaining in this queue.",
        )
    return update_queue_token_status(db, next_token.id, "called")


def get_doctor_queue_snapshot(
    db: Session, hospital_id: int, doctor_id: int, queue_date: date
) -> dict:
    tokens = (
        db.query(QueueToken)
        .filter(
            QueueToken.hospital_id == hospital_id,
            QueueToken.doctor_id == doctor_id,
            QueueToken.queue_date == queue_date,
        )
        .order_by(QueueToken.token_sequence.asc())
        .all()
    )
    serving = next(
        (t.token_number for t in tokens if t.status in ("in_consultation", "called")),
        None,
    )
    return {
        "hospital_id": hospital_id,
        "doctor_id": doctor_id,
        "queue_date": queue_date.isoformat(),
        "currently_serving_token": serving,
        "waiting_count": sum(1 for t in tokens if t.status == "waiting"),
        "tokens": [serialize_queue_token(db, t, serving) for t in tokens],
    }
