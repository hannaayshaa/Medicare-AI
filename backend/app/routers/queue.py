from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    UserRole,
    enforce_hospital_access,
    get_current_user,
    get_hospital_admin_hospital_id,
    require_roles,
)
from app.models.appointment import Appointment
from app.models.queue import QueueToken
from app.models.user import User
from app.schemas.advanced import (
    QueueCheckInRequest,
    QueueStatusUpdateRequest,
    QueueTokenResponse,
)
from app.services.queue_service import (
    call_next_patient_in_queue,
    check_in_appointment,
    get_doctor_queue_snapshot,
    queue_ws_manager,
    serialize_queue_token,
    update_queue_token_status,
)

router = APIRouter(tags=["Live Queue"])


def _today() -> date:
    return datetime.now(timezone.utc).date()


@router.post("/api/queue/check-in", response_model=QueueTokenResponse, status_code=status.HTTP_201_CREATED)
async def api_queue_check_in(
    payload: QueueCheckInRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    appt = (
        db.query(Appointment)
        .filter(Appointment.id == payload.appointment_id, Appointment.deleted_at.is_(None))
        .first()
    )
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    if current_user.role == UserRole.PATIENT.value:
        if not current_user.patient_profile or appt.patient_id != current_user.patient_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        enforce_hospital_access(db, current_user, appt.hospital_id)
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile or appt.doctor_id != current_user.doctor_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    token = check_in_appointment(db, payload.appointment_id, current_user.id)
    snapshot = get_doctor_queue_snapshot(db, token.hospital_id, token.doctor_id, token.queue_date)
    await queue_ws_manager.broadcast(token.hospital_id, token.doctor_id, snapshot)
    return serialize_queue_token(db, token, snapshot["currently_serving_token"])


@router.get("/api/queue/my-tokens", response_model=List[QueueTokenResponse])
def api_my_queue_tokens(
    current_user: User = Depends(require_roles(UserRole.PATIENT)),
    db: Session = Depends(get_db),
):
    if not current_user.patient_profile:
        return []
    tokens = (
        db.query(QueueToken)
        .filter(QueueToken.patient_id == current_user.patient_profile.id)
        .order_by(QueueToken.queue_date.desc(), QueueToken.id.desc())
        .all()
    )
    return [serialize_queue_token(db, t) for t in tokens]


@router.get("/api/queue/doctor")
def api_doctor_queue(
    hospital_id: Optional[int] = Query(default=None),
    doctor_id: Optional[int] = Query(default=None),
    queue_date: Optional[date] = Query(default=None),
    current_user: User = Depends(
        require_roles(UserRole.DOCTOR, UserRole.HOSPITAL_ADMIN, UserRole.PLATFORM_ADMIN)
    ),
    db: Session = Depends(get_db),
):
    q_date = queue_date or _today()

    if current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Doctor profile missing.")
        doc_id = current_user.doctor_profile.id
        if hospital_id:
            return get_doctor_queue_snapshot(db, hospital_id, doc_id, q_date)
        # All hospitals for this doctor on q_date
        tokens = (
            db.query(QueueToken)
            .filter(QueueToken.doctor_id == doc_id, QueueToken.queue_date == q_date)
            .order_by(QueueToken.hospital_id.asc(), QueueToken.token_sequence.asc())
            .all()
        )
        return {
            "doctor_id": doc_id,
            "queue_date": q_date.isoformat(),
            "waiting_count": sum(1 for t in tokens if t.status == "waiting"),
            "tokens": [serialize_queue_token(db, t) for t in tokens],
        }

    if current_user.role == UserRole.HOSPITAL_ADMIN.value:
        hosp_id = get_hospital_admin_hospital_id(db, current_user)
        if doctor_id:
            return get_doctor_queue_snapshot(db, hosp_id, doctor_id, q_date)
        tokens = (
            db.query(QueueToken)
            .filter(QueueToken.hospital_id == hosp_id, QueueToken.queue_date == q_date)
            .order_by(QueueToken.doctor_id.asc(), QueueToken.token_sequence.asc())
            .all()
        )
        return {
            "hospital_id": hosp_id,
            "queue_date": q_date.isoformat(),
            "waiting_count": sum(1 for t in tokens if t.status == "waiting"),
            "tokens": [serialize_queue_token(db, t) for t in tokens],
        }

    # Platform admin
    q = db.query(QueueToken).filter(QueueToken.queue_date == q_date)
    if hospital_id:
        q = q.filter(QueueToken.hospital_id == hospital_id)
    if doctor_id:
        q = q.filter(QueueToken.doctor_id == doctor_id)
    tokens = q.order_by(QueueToken.token_sequence.asc()).all()
    return {
        "queue_date": q_date.isoformat(),
        "waiting_count": sum(1 for t in tokens if t.status == "waiting"),
        "tokens": [serialize_queue_token(db, t) for t in tokens],
    }


@router.post("/api/queue/call-next", response_model=QueueTokenResponse)
async def api_call_next(
    hospital_id: int = Query(...),
    doctor_id: Optional[int] = Query(default=None),
    queue_date: Optional[date] = Query(default=None),
    current_user: User = Depends(require_roles(UserRole.DOCTOR, UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    q_date = queue_date or _today()
    if current_user.role == UserRole.DOCTOR.value:
        doc_id = current_user.doctor_profile.id
    else:
        enforce_hospital_access(db, current_user, hospital_id)
        if not doctor_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="doctor_id is required when calling next as hospital admin.",
            )
        doc_id = doctor_id

    token = call_next_patient_in_queue(db, hospital_id, doc_id, q_date)
    snapshot = get_doctor_queue_snapshot(db, hospital_id, doc_id, q_date)
    await queue_ws_manager.broadcast(hospital_id, doc_id, snapshot)
    return serialize_queue_token(db, token, snapshot["currently_serving_token"])


@router.patch("/api/queue/tokens/{token_id}/status", response_model=QueueTokenResponse)
async def api_update_queue_status(
    token_id: int,
    payload: QueueStatusUpdateRequest,
    current_user: User = Depends(
        require_roles(UserRole.DOCTOR, UserRole.HOSPITAL_ADMIN, UserRole.PATIENT)
    ),
    db: Session = Depends(get_db),
):
    token = db.query(QueueToken).filter(QueueToken.id == token_id).first()
    if not token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Queue token not found.")

    if current_user.role == UserRole.PATIENT.value:
        if (
            not current_user.patient_profile
            or token.patient_id != current_user.patient_profile.id
            or payload.status != "cancelled"
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif current_user.role == UserRole.DOCTOR.value:
        if not current_user.doctor_profile or token.doctor_id != current_user.doctor_profile.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    elif current_user.role == UserRole.HOSPITAL_ADMIN.value:
        enforce_hospital_access(db, current_user, token.hospital_id)

    updated = update_queue_token_status(db, token_id, payload.status)
    snapshot = get_doctor_queue_snapshot(db, updated.hospital_id, updated.doctor_id, updated.queue_date)
    await queue_ws_manager.broadcast(updated.hospital_id, updated.doctor_id, snapshot)
    return serialize_queue_token(db, updated, snapshot["currently_serving_token"])


@router.websocket("/ws/queue/{hospital_id}/{doctor_id}")
async def ws_queue_updates(websocket: WebSocket, hospital_id: int, doctor_id: int):
    await queue_ws_manager.connect(hospital_id, doctor_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        queue_ws_manager.disconnect(hospital_id, doctor_id, websocket)
    except Exception:
        queue_ws_manager.disconnect(hospital_id, doctor_id, websocket)
