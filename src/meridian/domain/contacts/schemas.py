"""联系人查询 DTO 与输入归一化（无 ORM）。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.formats.vcard.parse import digits_only


@dataclass(frozen=True)
class PhoneSuffix:
    """digits_only 之后的后 N 位数字（N 由 ``contacts.phone_suffix_digits`` 决定）。"""

    digits: str


def normalize_search_text(q: str) -> str:
    return q.strip()


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def parse_phone_suffix(phone: str, *, suffix_digits: int) -> PhoneSuffix | None:
    digits = digits_only(phone)
    if len(digits) < suffix_digits:
        return None
    return PhoneSuffix(digits=digits[-suffix_digits:])
