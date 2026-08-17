from meridian.domain.contacts.schemas import (
    PhoneSuffix,
    normalize_email,
    normalize_search_text,
    parse_phone_suffix,
)
from meridian.domain.contacts.service import ContactService

__all__ = [
    "ContactService",
    "PhoneSuffix",
    "normalize_email",
    "normalize_search_text",
    "parse_phone_suffix",
]
