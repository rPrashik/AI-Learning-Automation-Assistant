"""Validate business questions and lead submissions."""

import re
from unicodedata import category

MAX_QUESTION_CHARS = 2_000
EXPERIENCE_LEVELS = ("Beginner", "Intermediate", "Advanced")


def validate_question(question: str) -> str:
    """Reject blank or oversized input and return the trimmed question."""
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Enter a question before sending.")
    if len(question) > MAX_QUESTION_CHARS:
        raise ValueError("Keep your question to 2,000 characters or fewer.")
    return question.strip()


def lead_text(value: str, label: str, maximum: int, minimum: int = 0) -> str:
    """Trim a lead field and enforce its length."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be text.")
    value = value.strip()
    if len(value) < minimum:
        raise ValueError(f"{label} must contain at least {minimum} characters.")
    if len(value) > maximum:
        raise ValueError(f"{label} must contain at most {maximum} characters.")
    return value


def normalize_email(email: str) -> str:
    """Normalize and validate a basic email address."""
    email = lead_text(email, "Email", 254, 1).lower()
    local, separator, domain = email.partition("@")
    labels = domain.split(".")
    if (
        not separator or not local or len(local) > 64 or len(labels) < 2
        or any(not re.fullmatch(r"[\w!#$%&'*+/=?^`{|}~-]+", part)
               for part in local.split("."))
        or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
               for label in labels)
    ):
        raise ValueError("Enter a valid email address.")
    return email


def validate_lead(
    full_name: str, email: str, area_of_interest: str,
    phone: str, enquiry: str, consent: bool,
) -> dict[str, str | None]:
    """Return normalized lead fields after explicit consent."""
    if consent is not True:
        raise ValueError("Explicit consent is required to store the enquiry.")
    name = lead_text(full_name, "Full name", 100, 2)
    if not any(char.isalpha() for char in name) or not all(
        category(char)[0] in "LM" or char in " -'’" for char in name
    ):
        raise ValueError("Use letters, spaces, hyphens or apostrophes in the name.")
    phone = lead_text(phone, "Phone", 40)
    digits = re.sub(r"[^0-9]", "", phone)
    if phone and (
        not re.fullmatch(r"\+?(?:[0-9 -]|\([0-9]+\))+", phone)
        or not 7 <= len(digits) <= 15
    ):
        raise ValueError("Enter a valid phone number with 7 to 15 digits.")
    normalized_phone = ("+" if phone.startswith("+") else "") + digits
    return {
        "full_name": " ".join(name.split()),
        "email": normalize_email(email),
        "phone": normalized_phone or None,
        "area_of_interest": lead_text(area_of_interest, "Area of interest", 100, 1),
        "enquiry": lead_text(enquiry, "Enquiry", 1000) or None,
    }
