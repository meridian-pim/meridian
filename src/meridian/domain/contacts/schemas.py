"""联系人查询 DTO 与输入归一化（无 ORM）。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.formats.vcard.parse import digits_only

MIN_PHONE_SUFFIX_DIGITS = 8


@dataclass(frozen=True)
class PhoneSuffix:
    """digits_only 之后的后 8 位数字。"""

    digits: str


def normalize_search_text(q: str) -> str:
    return q.strip()


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def parse_phone_suffix(phone: str) -> PhoneSuffix | None:
    digits = digits_only(phone)
    if len(digits) < MIN_PHONE_SUFFIX_DIGITS:
        return None
    return PhoneSuffix(digits=digits[-MIN_PHONE_SUFFIX_DIGITS:])
