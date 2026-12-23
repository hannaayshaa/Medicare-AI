import logging
import smtplib
from email.message import EmailMessage
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("medicare_ai.email")


def send_email(
    to_email: str,
    subject: str,
    body_text: str,
    body_html: Optional[str] = None,
) -> tuple[bool, Optional[str]]:
    """Send an email via SMTP if enabled, otherwise log cleanly in development mode."""
    if not settings.SMTP_ENABLED or not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        logger.info(
            "[DEV EMAIL SIMULATED] To=%s | Subject=%s | Body=%s",
            to_email,
            subject,
            body_text[:180],
        )
        return True, None

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    msg["To"] = to_email
    msg.set_content(body_text)
    if body_html:
        msg.add_alternative(body_html, subtype="html")

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
            server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return True, None
    except Exception as exc:
        logger.warning("SMTP send failed for %s: %s", to_email, exc)
        return False, str(exc)
