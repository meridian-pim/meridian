"""iCalendar 组件树：按属性顺序保留全部字段（含 X-*）。"""

from __future__ import annotations

from dataclasses import dataclass, field

from meridian.core.errors import InvalidPayloadError
from meridian.formats.fold import unfold


@dataclass
class CalProp:
    name: str
    params: tuple[tuple[str, str], ...]
    value: str

    def param(self, key: str) -> str | None:
        want = key.upper()
        for name, value in self.params:
            if name.upper() == want:
                return value
        return None


@dataclass
class CalComponent:
    name: str
    props: list[CalProp] = field(default_factory=list)
    components: list[CalComponent] = field(default_factory=list)

    def get(self, name: str) -> CalProp | None:
        want = name.upper()
        for prop in self.props:
            if prop.name == want:
                return prop
        return None

    def get_all(self, name: str) -> list[CalProp]:
        want = name.upper()
        return [prop for prop in self.props if prop.name == want]

    def text(self, name: str) -> str | None:
        prop = self.get(name)
        if prop is None:
            return None
        return unescape_text(prop.value)

    def replace(self, name: str, value: str, params: tuple[tuple[str, str], ...] = ()) -> None:
        want = name.upper()
        replacement = CalProp(want, params, value)
        for index, prop in enumerate(self.props):
            if prop.name == want:
                self.props[index] = replacement
                return
        self.props.append(replacement)

    def remove_all(self, name: str) -> None:
        want = name.upper()
        self.props = [prop for prop in self.props if prop.name != want]


def unescape_text(value: str) -> str:
    out: list[str] = []
    escaped = False
    for char in value:
        if escaped:
            if char in "nN":
                out.append("\n")
            else:
                out.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        else:
            out.append(char)
    return "".join(out)


def escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def split_csv(value: str) -> list[str]:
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
        elif char == ",":
            item = unescape_text("".join(buf)).strip()
            if item:
                parts.append(item)
            buf = []
        else:
            buf.append(char)
    item = unescape_text("".join(buf)).strip()
    if item:
        parts.append(item)
    return parts


def parse_line(line: str) -> CalProp:
    in_quote = False
    colon = -1
    for index, char in enumerate(line):
        if char == '"':
            in_quote = not in_quote
        elif char == ":" and not in_quote:
            colon = index
            break
    if colon < 0:
        msg = f"iCalendar 行缺少冒号: {line[:80]}"
        raise InvalidPayloadError(msg)
    head, value = line[:colon], line[colon + 1 :]
    tokens = _split_unquoted(head, ";")
    name = tokens[0].upper()
    params: list[tuple[str, str]] = []
    for token in tokens[1:]:
        if "=" not in token:
            params.append((token.upper(), ""))
            continue
        key, raw = token.split("=", 1)
        params.append((key.upper(), raw.strip('"')))
    return CalProp(name=name, params=tuple(params), value=value)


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


def parse_tree(data: str | bytes, *, require_single_root: bool = False) -> CalComponent:
    """解析 iCalendar 树。兼容旧输入时沿用最后一个根组件。"""
    lines = [line for line in unfold(data) if line]
    if not lines:
        raise InvalidPayloadError("空的 iCalendar 数据")
    items = [parse_line(line) for line in lines]
    stack: list[CalComponent] = []
    root: CalComponent | None = None
    for item in items:
        if item.name == "BEGIN":
            if require_single_root and not stack and root is not None:
                raise InvalidPayloadError("只允许单一 iCalendar 根组件")
            stack.append(CalComponent(name=item.value.upper()))
            continue
        if item.name == "END":
            if not stack:
                raise InvalidPayloadError("多余的 END")
            finished = stack.pop()
            if finished.name != item.value.upper():
                msg = f"BEGIN/END 不匹配: {finished.name} vs {item.value}"
                raise InvalidPayloadError(msg)
            if stack:
                stack[-1].components.append(finished)
            else:
                root = finished
            continue
        if not stack:
            raise InvalidPayloadError("属性出现在组件外")
        stack[-1].props.append(item)
    if root is None or stack:
        raise InvalidPayloadError("组件未闭合")
    return root


def format_prop(prop: CalProp) -> str:
    head = prop.name
    for key, value in prop.params:
        if not value:
            head += f";{key}"
            continue
        if _needs_quotes(value):
            head += f';{key}="{value}"'
        else:
            head += f";{key}={value}"
    return f"{head}:{prop.value}"


def _needs_quotes(value: str) -> bool:
    return any(char in value for char in ";:,")


def serialize_tree(component: CalComponent) -> bytes:
    lines: list[str] = [f"BEGIN:{component.name}"]
    lines.extend(format_prop(prop) for prop in component.props)
    body = "\r\n".join(lines)
    chunks = [body.encode("utf-8")]
    for child in component.components:
        chunks.append(serialize_tree(child).rstrip(b"\r\n"))
    chunks.append(f"END:{component.name}".encode())
    return b"\r\n".join(chunks) + b"\r\n"


def find_main_components(tree: CalComponent) -> list[CalComponent]:
    return [child for child in tree.components if child.name in {"VEVENT", "VTODO", "VJOURNAL"}]
