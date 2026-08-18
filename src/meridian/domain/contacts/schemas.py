"""联系人查询 DTO 与输入归一化（无 ORM）。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.formats.vcard.parse import digits_only


@dataclass(frozen=True)
class PhoneSuffix:
    """digits_only 之后的后 N 位数字（N 由 ``contacts.phone_suffix_digits`` 决定）。"""

    digits: str


@dataclass(frozen=True)
class ContactValue:
    """邮箱或电话：``label`` / ``preferred`` 对应 TYPE 与 PREF。"""

    value: str
    label: str | None = None
    preferred: bool = False


@dataclass(frozen=True)
class ContactAddressFields:
    """结构化 ADR。``formatted`` 写入 LABEL，parse 投影里 ``formatted`` 仍为 None。"""

    label: str | None = None
    street: str | None = None
    locality: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country: str | None = None
    formatted: str | None = None


@dataclass(frozen=True)
class ContactDateFields:
    """生日 / 纪念日 / 自定义日期。``year`` 缺省时按 vCard 3.0 Apple omit-year 写出。"""

    kind: str
    month: int
    day: int
    year: int | None = None
    label: str | None = None


@dataclass(frozen=True)
class ContactFields:
    """REST 创建联系人的结构化字段。

    ``None`` 在 create 时表示省略；在 PATCH 时表示不改该字段。
    空列表清空多值属性；空字符串清空对应单值属性。

    ``custom_fields`` 与 ``parse()`` 往返：键若已是 ``X-*`` 则原样写成该属性；
    否则写成 ``X-MERIDIAN-CUSTOM-<KEY>``。不把整份 dict 塞进单个 JSON X-prop，
    否则 parse 只能得到一个 ``X-MERIDIAN-CUSTOM`` 字符串。
    """

    fn: str | None = None
    family_name: str | None = None
    given_name: str | None = None
    additional: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    nickname: str | None = None
    organization: str | None = None
    job_title: str | None = None
    notes: str | None = None
    emails: list[ContactValue] | None = None
    phones: list[ContactValue] | None = None
    addresses: list[ContactAddressFields] | None = None
    dates: list[ContactDateFields] | None = None
    categories: list[str] | None = None
    tags: list[str] | None = None
    custom_fields: dict[str, str] | None = None
    uid: str | None = None


def normalize_search_text(q: str) -> str:
    return q.strip()


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def parse_phone_suffix(phone: str, *, suffix_digits: int) -> PhoneSuffix | None:
    digits = digits_only(phone)
    if len(digits) < suffix_digits:
        return None
    return PhoneSuffix(digits=digits[-suffix_digits:])
