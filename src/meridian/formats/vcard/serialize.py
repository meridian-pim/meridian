"""vCard 写回。"""

from __future__ import annotations

import base64
import binascii
import re

from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.formats.fold import as_bytes, canonical_bytes
from meridian.formats.vcard.structure import VCard, VCardProp, parse_card, serialize_card

_BASE64_WS = re.compile(r"\s+")

_MIME_TO_TYPE = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/gif": "GIF",
    "image/webp": "WEBP",
    "image/bmp": "BMP",
    "image/tiff": "TIFF",
}

_TYPE_TO_MIME = {
    "JPEG": "image/jpeg",
    "JPG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
    "BMP": "image/bmp",
    "TIFF": "image/tiff",
}


def serialize(card: VCard) -> bytes:
    return canonical_bytes(serialize_card(card))


def get_photo(raw: str | bytes) -> tuple[bytes, str]:
    """从 raw_vcard 取出内联 PHOTO 的字节与 MIME。URI 型 PHOTO 不拉取。"""
    photo = parse_card(as_bytes(raw)).get("PHOTO")
    if photo is None or not photo.value.strip():
        raise NotFoundError("联系人没有照片")
    if _is_uri_photo(photo):
        raise InvalidPayloadError("PHOTO 是 URI，没有内联数据")
    payload = _BASE64_WS.sub("", photo.value)
    try:
        data = base64.b64decode(payload, validate=False)
    except binascii.Error as exc:
        raise InvalidPayloadError("PHOTO 不是合法 base64") from exc
    return data, _photo_mime(photo)


def set_photo(raw: str | bytes, data: bytes, mime: str) -> bytes:
    """写入 ``PHOTO;ENCODING=b;TYPE=JPEG:base64``（TYPE 随 mime 变化）。"""
    if not data:
        raise InvalidPayloadError("照片内容不能为空")
    card = parse_card(as_bytes(raw))
    encoded = base64.b64encode(data).decode("ascii")
    card.replace_photo(encoded, (("ENCODING", "b"), ("TYPE", _photo_type(mime))))
    return serialize(card)


def remove_photo(raw: str | bytes) -> bytes:
    """删除全部 PHOTO 属性。"""
    card = parse_card(as_bytes(raw))
    card.remove_all("PHOTO")
    return serialize(card)


def _photo_type(mime: str) -> str:
    cleaned = mime.strip().lower()
    if cleaned in _MIME_TO_TYPE:
        return _MIME_TO_TYPE[cleaned]
    if cleaned.startswith("image/") and cleaned.split("/", 1)[1]:
        return cleaned.split("/", 1)[1].upper()
    if cleaned:
        return cleaned.upper()
    return "JPEG"


def _photo_mime(prop: VCardProp) -> str:
    type_param = prop.param("TYPE") or "JPEG"
    first = type_param.split(",")[0].strip()
    if "/" in first:
        return first.lower()
    return _TYPE_TO_MIME.get(first.upper(), f"image/{first.lower()}")


def _is_uri_photo(prop: VCardProp) -> bool:
    value_param = (prop.param("VALUE") or "").upper()
    if value_param == "URI":
        return True
    encoding = (prop.param("ENCODING") or "").upper()
    if encoding in {"B", "BASE64"}:
        return False
    stripped = prop.value.strip()
    return stripped.startswith(("http://", "https://"))
