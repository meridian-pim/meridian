"""联系人 REST pydantic 模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

type ContactDateKind = Literal["birthday", "anniversary", "custom"]


class ContactValueIn(BaseModel):
    """邮箱或电话通道。"""

    value: str
    label: str | None = None
    preferred: bool = False


class ContactAddressIn(BaseModel):
    """结构化地址。"""

    label: str | None = None
    street: str | None = None
    locality: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country: str | None = None
    formatted: str | None = None


class ContactDateIn(BaseModel):
    """生日、纪念日或自定义日期。"""

    kind: ContactDateKind
    month: int
    day: int
    year: int | None = None
    label: str | None = None


class ContactFieldsIn(BaseModel):
    """联系人结构化字段；CREATE / PATCH 共用。"""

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
    emails: list[ContactValueIn] | None = None
    phones: list[ContactValueIn] | None = None
    addresses: list[ContactAddressIn] | None = None
    dates: list[ContactDateIn] | None = None
    categories: list[str] | None = None
    tags: list[str] | None = None
    custom_fields: dict[str, str] | None = None
    uid: str | None = None


class ContactCreateIn(ContactFieldsIn):
    """创建联系人。"""

    addressbook_id: int


class ContactPatchIn(ContactFieldsIn):
    """PATCH：未出现的字段保持不变；空列表清空 emails/phones 等。"""


class ContactWriteOut(BaseModel):
    """联系人写入结果。不含 collection_id（与现有 JSON 一致）。"""

    id: int
    href: str
    etag: str
    uid: str | None = None


class ContactPhotoWriteOut(BaseModel):
    """写入 PHOTO 后返回新的资源 ETag。"""

    etag: str


class ContactListItemOut(BaseModel):
    """联系人列表行。"""

    id: int
    display_name: str | None
    sort_name: str | None
    organization: str | None
    nickname: str | None = None
    notes: str | None = None
    job_title: str | None = None
    email: str | None = None
    phone: str | None = None
    tags: list[str] = []
    has_photo: bool
    photo_hash: str | None = None
    collection_id: int


class UnstructuredPropertyOut(BaseModel):
    """vCard 中未映射到结构化字段的属性，供「其它信息（只读）」直接渲染。"""

    name: str
    value: str
    params: dict[str, str] = Field(default_factory=dict)
    group: str | None = None


class ContactOut(BaseModel):
    """联系人详情，含 raw vCard 与未结构化属性。"""

    id: int
    uid: str | None
    href: str
    etag: str
    collection_id: int
    display_name: str | None
    sort_name: str | None
    has_photo: bool
    fn: str | None
    family_name: str | None
    given_name: str | None
    additional: str | None
    prefix: str | None
    suffix: str | None
    nickname: str | None
    organization: str | None
    job_title: str | None
    notes: str | None
    emails: list[ContactValueIn]
    phones: list[ContactValueIn]
    addresses: list[ContactAddressIn]
    dates: list[ContactDateIn]
    categories: list[str]
    custom_fields: dict[str, str]
    raw_data: str
    unstructured_properties: list[UnstructuredPropertyOut] = Field(default_factory=list)
