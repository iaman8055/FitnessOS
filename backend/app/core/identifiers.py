"""Normalisation of login identifiers (email or E.164 phone)."""

import re

from email_validator import EmailNotValidError, validate_email

_E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")


def normalize_email(value: str) -> str | None:
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        return None


def normalize_phone(value: str, default_country_code: str = "91") -> str | None:
    """'+91 98765-43210' → '+919876543210'; a bare 10-digit number gets the default code."""
    digits = re.sub(r"[\s\-().]", "", value.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if re.fullmatch(r"[0-9]{10}", digits):
        digits = f"+{default_country_code}{digits}"
    return digits if _E164.match(digits) else None


def classify_identifier(value: str, default_country_code: str = "91") -> tuple[str, str] | None:
    """Returns ("email", normalized) or ("phone", normalized), or None if neither."""
    if "@" in value:
        email = normalize_email(value)
        return ("email", email) if email else None
    phone = normalize_phone(value, default_country_code)
    return ("phone", phone) if phone else None
