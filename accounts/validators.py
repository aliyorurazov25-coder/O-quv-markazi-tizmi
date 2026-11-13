import re

from django.core.validators import RegexValidator

phone_validator = RegexValidator(
    regex=r"^\+998\d{9}$",
    message="Telefon raqam +998XXXXXXXXX formatida bo'lishi kerak",
)


def normalize_phone(value: str) -> str:
    """'90 123-45-67', '998901234567', '+998 (90) 123 45 67' → '+998901234567'."""
    if not value:
        return ""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 9:
        digits = "998" + digits
    return "+" + digits if digits else ""
