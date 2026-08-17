"""address-data 部分检索与输出版本（RFC 6352 §10.4）。"""

from __future__ import annotations

from dataclasses import dataclass

from lxml import etree

from meridian.core.errors import InvalidPayloadError
from meridian.dav.webdav.xml import NS_CARDDAV, localname, namespace
from meridian.formats.vcard.select import select_props
from meridian.formats.vcard.version import to_version


@dataclass(frozen=True, slots=True)
class AddressDataSpec:
    names: frozenset[str] | None = None
    version: str | None = None
    content_type: str | None = None

    @property
    def identity(self) -> bool:
        return self.names is None and self.version is None


def parse_address_data_element(el: etree._Element | None) -> AddressDataSpec:
    if el is None:
        return AddressDataSpec()
    version = (el.get("version") or "").strip() or None
    if version is not None and version not in {"3.0", "4.0"}:
        raise InvalidPayloadError("不支持的 address-data 版本", value=version)
    content_type = (el.get("content-type") or "").strip() or None
    names: set[str] = set()
    saw_prop = False
    for child in _elements(el):
        if namespace(child) != NS_CARDDAV:
            continue
        if localname(child) == "allprop":
            return AddressDataSpec(names=None, version=version, content_type=content_type)
        if localname(child) == "prop":
            saw_prop = True
            name = (child.get("name") or "").upper()
            if not name:
                raise InvalidPayloadError("address-data prop 缺少 name")
            names.add(name)
    return AddressDataSpec(
        names=frozenset(names) if saw_prop else None,
        version=version,
        content_type=content_type,
    )


def render_address_data(raw: str | bytes, spec: AddressDataSpec) -> str:
    payload: str | bytes = raw
    if spec.version is not None:
        payload = to_version(payload, spec.version)
    return select_props(payload, spec.names, version=None).decode("utf-8")


def _elements(parent: etree._Element) -> list[etree._Element]:
    return [child for child in parent if isinstance(child.tag, str)]
