"""vCard 属性列表，保留 group 与未知 X-*。"""

from __future__ import annotations

from dataclasses import dataclass

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import unfold


@dataclass
class VCardProp:
    group: str | None
    name: str
    params: tuple[tuple[str, str], ...]
    value: str
    raw_name: str | None = None

    def param(self, key: str) -> str | None:
        want = key.upper()
        for name, value in self.params:
            if name.upper() == want:
                return value
        return None

    @property
    def types(self) -> list[str]:
        values: list[str] = []
        for name, value in self.params:
            if name.upper() != "TYPE":
                continue
            values.extend(part.strip().strip('"') for part in value.split(",") if part.strip())
        return values


@dataclass
class VCard:
    props: list[VCardProp]

    def get(self, name: str) -> VCardProp | None:
        want = name.upper()
        for prop in self.props:
            if prop.name == want:
                return prop
        return None

    def get_all(self, name: str) -> list[VCardProp]:
        want = name.upper()
        return [prop for prop in self.props if prop.name == want]

    def text(self, name: str) -> str | None:
        prop = self.get(name)
        return unescape(prop.value) if prop else None

    def replace(self, name: str, value: str, params: tuple[tuple[str, str], ...] = ()) -> None:
        want = name.upper()
        replacement = VCardProp(None, want, params, value)
        for index, prop in enumerate(self.props):
            if prop.name == want and prop.group is None:
                self.props[index] = replacement
                return
        self.props.append(replacement)

    def remove_all(self, name: str) -> None:
        want = name.upper()
        self.props = [prop for prop in self.props if prop.name != want]

    def replace_photo(self, value: str, params: tuple[tuple[str, str], ...] = ()) -> None:
        """替换任意 PHOTO（含带 group 的），不碰其它属性。"""
        replacement = VCardProp(None, "PHOTO", params, value)
        for index, prop in enumerate(self.props):
            if prop.name == "PHOTO":
                self.props[index] = replacement
                return
        self.props.append(replacement)


def unescape(value: str) -> str:
    out: list[str] = []
    escaped = False
    for char in value:
        if escaped:
            out.append("\n" if char in "nN" else char)
            escaped = False
        elif char == "\\":
            escaped = True
        else:
            out.append(char)
    return "".join(out)


def escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def split_semicolons(value: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    escaped = False
    for char in value:
        if escaped:
            buf.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
            buf.append(char)
        elif char == ";":
            parts.append(unescape("".join(buf)))
            buf = []
        else:
            buf.append(char)
    parts.append(unescape("".join(buf)))
    return parts


def parse_line(line: str) -> VCardProp:
    in_quote = False
    colon = -1
    for index, char in enumerate(line):
        if char == '"':
            in_quote = not in_quote
        elif char == ":" and not in_quote:
            colon = index
            break
    if colon < 0:
        raise InvalidPayloadError(f"vCard 行缺少冒号: {line[:80]}")
    head, value = line[:colon], line[colon + 1 :]
    tokens = _split_unquoted(head, ";")
    name_token = tokens[0]
    group: str | None = None
    if "." in name_token:
        group, name_token = name_token.split(".", 1)
    name = name_token.upper()
    params: list[tuple[str, str]] = []
    for token in tokens[1:]:
        if "=" not in token:
            params.append(("TYPE", token.strip('"')))
            continue
        key, raw = token.split("=", 1)
        params.append((key, raw.strip('"')))
    return VCardProp(group=group, name=name, params=tuple(params), value=value, raw_name=name_token)


def _split_unquoted(text: str, sep: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    in_quote = False
    for char in text:
        if char == '"':
            in_quote = not in_quote
            buf.append(char)
        elif char == sep and not in_quote:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(char)
    parts.append("".join(buf))
    return parts


def parse_card(data: str | bytes, *, require_single_root: bool = False) -> VCard:
    """解析 vCard。严格模式要求完整且无嵌套组件的单张名片。"""
    from meridian.formats.fold import as_bytes

    lines = [line for line in unfold(as_bytes(data)) if line]
    if not lines:
        raise InvalidPayloadError("空的 vCard 数据")
    props = [parse_line(line) for line in lines]
    if props[0].name != "BEGIN" or props[0].value.upper() != "VCARD":
        raise InvalidPayloadError("根组件必须是 VCARD")
    if props[-1].name != "END":
        raise InvalidPayloadError("vCard 未闭合")
    if require_single_root and (
        props[-1].value.upper() != "VCARD"
        or any(prop.name in {"BEGIN", "END"} for prop in props[1:-1])
    ):
        raise InvalidPayloadError("只允许不含其他组件的单一 vCard")
    vcard_begins = sum(
        1 for prop in props if prop.name == "BEGIN" and prop.value.upper() == "VCARD"
    )
    if vcard_begins != 1:
        raise InvalidPayloadError("只允许单一 vCard")
    inner = [prop for prop in props if prop.name not in {"BEGIN", "END"}]
    return VCard(props=inner)


def format_prop(prop: VCardProp) -> str:
    local = prop.raw_name or prop.name
    name = f"{prop.group}.{local}" if prop.group else local
    head = name
    for key, value in prop.params:
        if not value:
            head += f";{key}"
        elif any(char in value for char in ";:,"):
            head += f';{key}="{value}"'
        else:
            head += f";{key}={value}"
    return f"{head}:{prop.value}"


def serialize_card(card: VCard) -> bytes:
    lines = ["BEGIN:VCARD"]
    lines.extend(format_prop(prop) for prop in card.props)
    lines.append("END:VCARD")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
