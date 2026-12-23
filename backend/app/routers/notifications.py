from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import UserRole, get_current_user, require_roles
from app.models.notification import Notification
from app.models.user import User
from app.schemas.advanced import (
    NotificationPreferenceResponse,
    NotificationPreferenceUpdate,
    NotificationResponse,
)
from app.services.notification_service import (
    get_or_create_preferences,
    process_due_reminders_and_retries,
)

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("", response_model=List[NotificationResponse])
def api_list_notifications(
    unread_only: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        q = q.filter(Notification.read_at.is_(None))
    return q.order_by(Notification.created_at.desc()).limit(100).all()


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def api_mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    notif = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if not notif:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    notif.read_at = _utcnow()
    notif.status = "read"
    db.commit()
    db.refresh(notif)
    return notif


@router.post("/read-all")
def api_mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = _utcnow()
    notifs = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id, Notification.read_at.is_(None))
        .all()
    )
    for n in notifs:
        n.read_at = now
        n.status = "read"
    db.commit()
    return {"marked_read": len(notifs)}


@router.get("/preferences", response_model=NotificationPreferenceResponse)
def api_get_notification_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = get_or_create_preferences(db, current_user.id)
    db.commit()
    db.refresh(pref)
    return pref


@router.put("/preferences", response_model=NotificationPreferenceResponse)
def api_update_notification_preferences(
    payload: NotificationPreferenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = get_or_create_preferences(db, current_user.id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(pref, k, v)
    db.commit()
    db.refresh(pref)
    return pref


@router.post("/run-reminders")
def api_trigger_reminders(
    current_user: User = Depends(require_roles(UserRole.PLATFORM_ADMIN, UserRole.HOSPITAL_ADMIN)),
    db: Session = Depends(get_db),
):
    return process_due_reminders_and_retries(db)
