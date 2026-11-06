"""把多组件 .ics / .vcf 拆成单资源字节。"""

from __future__ import annotations

from collections import defaultdict

from meridian.core.errors import InvalidPayloadError
from meridian.formats.ical.serialize import serialize
from meridian.formats.ical.structure import CalComponent, find_main_components, parse_tree
from meridian.formats.vcard.parse import parse as parse_vcard
from meridian.formats.vcard.serialize import serialize as serialize_vcard
from meridian.formats.vcard.structure import parse_card


def split_ics(raw: bytes, *, allow_empty: bool = False) -> list[tuple[str, bytes]]:
    """按 UID 拆分日历；可选允许无事件的空日历。"""
    tree = parse_tree(raw)
    if tree.name != "VCALENDAR":
        raise InvalidPayloadError("根组件必须是 VCALENDAR")
    mains = find_main_components(tree)
    if not mains:
        if allow_empty:
            return []
        raise InvalidPayloadError("缺少 VEVENT / VTODO / VJOURNAL")
    grouped: dict[str, list[CalComponent]] = defaultdict(list)
    for component in mains:
        uid = (component.text("UID") or "").strip()
        if not uid:
            raise InvalidPayloadError("组件缺少 UID")
        grouped[uid].append(component)
    if len(grouped) == 1:
        uid = next(iter(grouped))
        return [(uid, raw)]
    timezones = [child for child in tree.components if child.name == "VTIMEZONE"]
    pieces: list[tuple[str, bytes]] = []
    for uid, components in grouped.items():
        cal = CalComponent(
            name="VCALENDAR",
            props=list(tree.props),
            components=[*timezones, *components],
        )
        pieces.append((uid, serialize(cal)))
    return pieces


def split_vcf(raw: bytes) -> list[tuple[str, bytes]]:
    """按 BEGIN:VCARD 切分；每张卡必须有 UID。"""
    text = raw.decode("utf-8")
    chunks: list[str] = []
    current: list[str] = []
    inside = False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        upper = line.upper()
        if upper == "BEGIN:VCARD":
            inside = True
            current = [line]
            continue
        if not inside:
            continue
        current.append(line)
        if upper == "END:VCARD":
            chunks.append("\r\n".join(current) + "\r\n")
            inside = False
            current = []
    if not chunks:
        raise InvalidPayloadError("缺少 VCARD")
    result: list[tuple[str, bytes]] = []
    for chunk in chunks:
        payload = chunk.encode()
        parsed = parse_vcard(payload)
        uid = (parsed.uid or "").strip()
        if not uid:
            raise InvalidPayloadError("联系人缺少 UID")
        result.append((uid, serialize_vcard(parse_card(payload))))
    return result
