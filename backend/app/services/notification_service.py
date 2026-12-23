from datetime import datetime, timedelta, timezone
import logging
from typing import Optional
import uuid

from sqlalchemy.orm import Session

from app.models.appointment import Appointment
from app.models.notification import Notification, NotificationPreference
from app.models.user import User
from app.utils.email import send_email

logger = logging.getLogger("medicare_ai.notifications")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_or_create_preferences(db: Session, user_id: int) -> NotificationPreference:
    pref = (
        db.query(NotificationPreference)
        .filter(NotificationPreference.user_id == user_id)
        .first()
    )
    if not pref:
        pref = NotificationPreference(user_id=user_id)
        db.add(pref)
        db.flush()
    return pref


def create_and_dispatch_notification(
    db: Session,
    user_id: int,
    notification_type: str,
    title: str,
    message: str,
    hospital_id: Optional[int] = None,
    appointment_id: Optional[int] = None,
    dedup_key: Optional[str] = None,
    channel: Optional[str] = None,
) -> Optional[Notification]:
    """Create a notification respecting user preferences and dedup_key, then send email if enabled."""
    if dedup_key:
        existing = db.query(Notification).filter(Notification.dedup_key == dedup_key).first()
        if existing:
            return existing

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        return None

    pref = get_or_create_preferences(db, user_id)

    if notification_type == "queue_update" and not pref.queue_updates:
        return None
    if notification_type == "prescription_ready" and not pref.prescription_alerts:
        return None
    if notification_type == "schedule_change" and not pref.schedule_changes:
        return None
    if notification_type == "reminder_24h" and not pref.reminder_24h:
        return None
    if notification_type == "reminder_1h" and not pref.reminder_1h:
        return None

    effective_channel = channel
    if effective_channel is None:
        if pref.in_app_enabled and pref.email_enabled:
            effective_channel = "both"
        elif pref.email_enabled:
            effective_channel = "email"
        else:
            effective_channel = "in_app"

    notif = Notification(
        user_id=user_id,
        hospital_id=hospital_id,
        appointment_id=appointment_id,
        notification_type=notification_type,
        title=title,
        message=message,
        channel=effective_channel,
        status="pending",
        dedup_key=dedup_key or f"{notification_type}:{user_id}:{uuid.uuid4().hex[:12]}",
    )
    db.add(notif)
    db.flush()

    if effective_channel in ("email", "both"):
        ok, err = send_email(user.email, f"MediCare AI: {title}", message)
        if ok:
            notif.status = "sent"
            notif.sent_at = _utcnow()
        else:
            notif.status = "failed"
            notif.retry_count += 1
            notif.last_error = err
    else:
        notif.status = "sent"
        notif.sent_at = _utcnow()

    return notif


def process_due_reminders_and_retries(db: Session) -> dict:
    """Check upcoming confirmed appointments for 24h & 1h reminders, and retry failed emails."""
    now = _utcnow()
    sent_count = 0
    retry_count = 0

    upcoming = (
        db.query(Appointment)
        .filter(
            Appointment.status.in_(["confirmed"]),
            Appointment.deleted_at.is_(None),
            Appointment.appointment_date >= now.date(),
            Appointment.appointment_date <= (now + timedelta(days=2)).date(),
        )
        .all()
    )

    for appt in upcoming:
        appt_dt = datetime.combine(appt.appointment_date, appt.start_time)
        delta = appt_dt - now
        hours_until = delta.total_seconds() / 3600.0

        if 23.0 <= hours_until <= 25.0:
            dedup = f"rem_24h_{appt.id}"
            patient_user_id = appt.patient.user_id if appt.patient else None
            if patient_user_id:
                n = create_and_dispatch_notification(
                    db,
                    user_id=patient_user_id,
                    notification_type="reminder_24h",
                    title="Appointment Reminder (24 Hours)",
                    message=(
                        f"Reminder: Your appointment {appt.appointment_code} with "
                        f"{appt.doctor.user.full_name} at {appt.hospital.name} is scheduled for "
                        f"{appt.appointment_date.isoformat()} at {appt.start_time.strftime('%H:%M')}."
                    ),
                    hospital_id=appt.hospital_id,
                    appointment_id=appt.id,
                    dedup_key=dedup,
                )
                if n:
                    sent_count += 1

        if 0.5 <= hours_until <= 1.5:
            dedup = f"rem_1h_{appt.id}"
            patient_user_id = appt.patient.user_id if appt.patient else None
            if patient_user_id:
                n = create_and_dispatch_notification(
                    db,
                    user_id=patient_user_id,
                    notification_type="reminder_1h",
                    title="Appointment Reminder (1 Hour)",
                    message=(
                        f"Starting soon: Your appointment {appt.appointment_code} with "
                        f"{appt.doctor.user.full_name} at {appt.hospital.name} begins at "
                        f"{appt.start_time.strftime('%H:%M')}. Please check in on arrival."
                    ),
                    hospital_id=appt.hospital_id,
                    appointment_id=appt.id,
                    dedup_key=dedup,
                )
                if n:
                    sent_count += 1

    # Retry failed notifications up to 3 attempts
    failed = (
        db.query(Notification)
        .filter(Notification.status == "failed", Notification.retry_count < 3)
        .all()
    )
    for notif in failed:
        user = db.query(User).filter(User.id == notif.user_id).first()
        if not user:
            continue
        ok, err = send_email(user.email, f"MediCare AI: {notif.title}", notif.message)
        notif.retry_count += 1
        if ok:
            notif.status = "sent"
            notif.sent_at = _utcnow()
            notif.last_error = None
            retry_count += 1
        else:
            notif.last_error = err

    db.commit()
    return {"reminders_processed": sent_count, "retries_succeeded": retry_count}
