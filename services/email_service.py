"""Send bounded SMTP confirmations for successfully stored course enquiries."""

from collections import deque
from email.message import EmailMessage
from email.utils import formataddr
import hashlib
import logging
import smtplib
import ssl
from threading import Lock
from time import monotonic

from config import get_configuration_value
from database import db
from utils.validators import lead_text, normalize_email

SENDER_NAME = "Course.hub AI | Enquiry"
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_TIMEOUT_SECONDS = 10
MAX_EMAILS_PER_MINUTE = 20
RECIPIENT_COOLDOWN_SECONDS = 300
SUBJECT = "Course Enquiry Received | Course.hub AI – Enquiry"

LOGGER = logging.getLogger(__name__)
_RATE_LOCK = Lock()
_RECENT_ATTEMPTS: deque[float] = deque()
_RECIPIENT_ATTEMPTS: dict[bytes, float] = {}


class EmailRateLimitError(Exception):
    """Raised when an email attempt exceeds the process-local rate limit."""


def _reserve_attempt(recipient: str, now: float | None = None) -> None:
    """Apply a global and per-recipient send-attempt limit without storing email text."""
    moment = monotonic() if now is None else now
    recipient_key = hashlib.sha256(recipient.casefold().encode("utf-8")).digest()
    with _RATE_LOCK:
        while _RECENT_ATTEMPTS and moment - _RECENT_ATTEMPTS[0] >= 60:
            _RECENT_ATTEMPTS.popleft()
        expired = [
            key for key, sent_at in _RECIPIENT_ATTEMPTS.items()
            if moment - sent_at >= RECIPIENT_COOLDOWN_SECONDS
        ]
        for key in expired:
            del _RECIPIENT_ATTEMPTS[key]
        previous = _RECIPIENT_ATTEMPTS.get(recipient_key)
        if previous is not None and moment - previous < RECIPIENT_COOLDOWN_SECONDS:
            raise EmailRateLimitError
        if len(_RECENT_ATTEMPTS) >= MAX_EMAILS_PER_MINUTE:
            raise EmailRateLimitError
        _RECENT_ATTEMPTS.append(moment)
        _RECIPIENT_ATTEMPTS[recipient_key] = moment


def _optional_line(label: str, value: object) -> str:
    """Format an optional stored value without fabricating missing details."""
    if not isinstance(value, str) or not value.strip():
        return ""
    return f"- {label}: {value.strip()}\n"


def build_confirmation_message(lead: dict, *, sender: str, public_url: str = "") -> EmailMessage:
    """Build the approved message from the committed lead record and course row."""
    if not isinstance(lead, dict):
        raise ValueError("Stored enquiry is unavailable.")
    recipient = normalize_email(lead.get("email", ""))
    name = lead_text(lead.get("full_name", ""), "Full name", 100, 2)
    lead_id = lead.get("id")
    if type(lead_id) is not int or lead_id < 1:
        raise ValueError("Stored enquiry is unavailable.")

    details = f"- Enquiry ID: {lead_id}\n"
    details += _optional_line("Course", lead.get("course_title"))
    details += _optional_line("Experience Level", lead.get("experience_level"))
    details += _optional_line("Preferred Timeline", lead.get("preferred_timeline"))
    app_link = f"Explore Course.hub AI:\n{public_url}\n\n" if public_url else ""
    body = (
        f"Dear {name},\n\n"
        "Thank you for connecting with Course.hub!\n\n"
        "We have successfully received your course enquiry.\n\n"
        "Your Enquiry Details:\n"
        f"{details}"
        "- Enquiry Status: Received Successfully\n\n"
        "Our team will review your enquiry and get in touch with you regarding "
        "further details and enrolment guidance.\n\n"
        "In the meantime, you can explore our course catalogue, generate a "
        "personalised learning roadmap, or ask questions using our AI Learning Assistant.\n\n"
        f"{app_link}"
        "Thank you for choosing Course.hub. We look forward to supporting your learning journey!\n\n"
        "Best regards,\n"
        "Team Course.hub\n"
        "Course.hub AI Assistant\n\n"
        "This is an automatically generated email confirming receipt of your enquiry."
    )
    message = EmailMessage()
    message["Subject"] = SUBJECT
    message["From"] = formataddr((SENDER_NAME, normalize_email(sender)))
    message["To"] = recipient
    message.set_content(body)
    return message


def send_enquiry_confirmation(lead_id: int, *, db_path: db.DatabasePath = None) -> bool:
    """Send one confirmation from committed database data; return success without raising."""
    try:
        username = get_configuration_value("SMTP_USERNAME")
        app_password = get_configuration_value("SMTP_APP_PASSWORD")
        if not username and not app_password:
            raise ValueError("SMTP credentials are not configured.")
        if not username or not app_password:
            raise ValueError("SMTP credentials are incomplete.")
        username = normalize_email(username)

        lead = db.get_enquiry_confirmation_data(lead_id, db_path)
        if lead is None:
            raise ValueError("Stored enquiry is unavailable.")
        message = build_confirmation_message(
            lead, sender=username, public_url=get_configuration_value("NIXIA_PUBLIC_URL"),
        )
        _reserve_attempt(lead["email"])
        password = "".join(app_password.split())
        if not password:
            raise ValueError("SMTP credentials are incomplete.")

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            smtp.ehlo()
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(username, password)
            refused = smtp.send_message(message)
            if refused:
                raise smtplib.SMTPRecipientsRefused(list(refused))
        return True
    except Exception as error:
        # SMTP exceptions can contain addresses or server responses; only log the type.
        LOGGER.warning("Enquiry confirmation email failed (%s)", type(error).__name__)
        return False
