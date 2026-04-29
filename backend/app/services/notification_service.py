"""
Notification service — fire-and-forget email dispatch.

When EMAIL_ENABLED=false (default in dev), messages are logged to stdout only.
Designed to be called via FastAPI BackgroundTasks so it never blocks the request.
"""

import logging
import smtplib
from email.mime.text import MIMEText

from app.core.config import settings

logger = logging.getLogger(__name__)


def _send_smtp(to: str, subject: str, body: str) -> None:
    msg = MIMEText(body, "plain")
    msg["Subject"] = subject
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.sendmail(settings.EMAIL_FROM, [to], msg.as_string())


def send(to: str, subject: str, body: str) -> None:
    """
    Send an email. Falls back to a log line when EMAIL_ENABLED is false.
    Safe to call from BackgroundTasks — exceptions are caught and logged.
    """
    if not settings.EMAIL_ENABLED:
        logger.info("[NOTIFICATION mock] to=%s | subject=%s | body=%s", to, subject, body)
        return
    try:
        _send_smtp(to, subject, body)
        logger.info("[NOTIFICATION sent] to=%s | subject=%s", to, subject)
    except Exception as exc:
        logger.error("[NOTIFICATION failed] to=%s | error=%s", to, exc)


# ── Canned notification helpers ───────────────────────────────────────────────

def notify_reviewer_assigned(to: str, contract_title: str, contract_id: int) -> None:
    send(
        to=to,
        subject=f"[CMS] You have been assigned to review: {contract_title}",
        body=(
            f"You have been assigned as a reviewer for contract #{contract_id} — {contract_title!r}.\n"
            "Please log in to review and submit your decision."
        ),
    )


def notify_approver_assigned(to: str, contract_title: str, contract_id: int) -> None:
    send(
        to=to,
        subject=f"[CMS] Approval required: {contract_title}",
        body=(
            f"Contract #{contract_id} — {contract_title!r} is awaiting your approval.\n"
            "Please log in to review and submit your decision."
        ),
    )


def notify_lifecycle_transition(to: str, contract_title: str, contract_id: int, new_status: str) -> None:
    send(
        to=to,
        subject=f"[CMS] Contract status updated: {contract_title}",
        body=(
            f"Contract #{contract_id} — {contract_title!r} has moved to status '{new_status}'."
        ),
    )


def notify_signature_requested(to: str, contract_title: str, sign_url: str) -> None:
    send(
        to=to,
        subject=f"[CMS] Signature required: {contract_title}",
        body=(
            f"You have been requested to sign contract {contract_title!r}.\n\n"
            f"Signing link (expires in 7 days):\n{sign_url}\n\n"
            "No account is required to sign."
        ),
    )
