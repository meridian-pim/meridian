"""iCalendar / vCard 共用的折行与展开（RFC 5545 / RFC 6350）。

规范化只动换行与折行，不重排、不删字段。
"""

from __future__ import annotations

FOLD_OCTETS = 75


def as_bytes(data: str | bytes) -> bytes:
    if isinstance(data, bytes):
        return data
    return data.encode("utf-8")


def unfold(data: str | bytes) -> list[str]:
    raw = as_bytes(data).replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    lines: list[bytes] = []
    for line in raw.split(b"\n"):
        if line.startswith((b" ", b"\t")) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    while lines and lines[-1] == b"":
        lines.pop()
    return [line.decode("utf-8") for line in lines]


def fold_line(line: str, *, limit: int = FOLD_OCTETS) -> str:
    encoded = line.encode("utf-8")
    if len(encoded) <= limit:
        return line
    chunks: list[bytes] = []
    remaining = encoded
    first = True
    while remaining:
        budget = limit if first else limit - 1
        take = remaining[:budget]
        while take:
            try:
                take.decode("utf-8")
            except UnicodeDecodeError:
                take = take[:-1]
                continue
            break
        if not take:
            take = remaining[:1]
            while len(take) < len(remaining):
                try:
                    take.decode("utf-8")
                    break
                except UnicodeDecodeError:
                    take = remaining[: len(take) + 1]
        chunks.append(take)
        remaining = remaining[len(take) :]
        first = False
    parts = [chunks[0].decode("utf-8")]
    parts.extend(" " + chunk.decode("utf-8") for chunk in chunks[1:])
    return "\r\n".join(parts)


def canonical_bytes(data: str | bytes) -> bytes:
    lines = unfold(data)
    folded = [fold_line(line) for line in lines if line != ""]
    if not folded:
        return b""
    return ("\r\n".join(folded) + "\r\n").encode("utf-8")
