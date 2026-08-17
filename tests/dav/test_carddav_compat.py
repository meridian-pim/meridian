"""Full DAV vs Compat DAV for address books (Phase 3.6)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.dav

_ANDROID_UA = "DAVx5/4.4.9-ose Android/14"

_TINY_PHOTO = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
    "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/"
    "wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAA"
    "AAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
)

_X_PROP_NAMES = tuple(f"X-FOO-{index}" for index in range(1, 11))


def _href() -> str:
    return f"{uuid.uuid4().hex}.vcf"


def _uid() -> str:
    return f"{uuid.uuid4().hex}@meridian.test"


def _dav_url(username: str, href: str) -> str:
    return f"/dav/addressbooks/{username}/contacts/{href}"


def _compat_url(username: str, href: str) -> str:
    return f"/compat/addressbooks/{username}/contacts/{href}"


def _vcard(
    *,
    uid: str,
    fn: str = "Ada Lovelace",
    extra: list[str] | None = None,
    categories: str | None = "work",
) -> bytes:
    lines = [
        "BEGIN:VCARD",
        "VERSION:3.0",
        f"UID:{uid}",
        f"FN:{fn}",
        "TEL;TYPE=CELL:+15550100",
        "EMAIL:ada@example.com",
        "NOTE:hi",
        "BDAY:1815-12-10",
    ]
    if categories is not None:
        lines.append(f"CATEGORIES:{categories}")
    if extra:
        lines.extend(extra)
    lines.append("END:VCARD")
    return ("\r\n".join(lines) + "\r\n").encode()


def _full_card(uid: str) -> bytes:
    extras = [f"{name}:{chr(ord('a') + index)}" for index, name in enumerate(_X_PROP_NAMES)]
    extras.append(f"PHOTO;ENCODING=b;TYPE=JPEG:{_TINY_PHOTO}")
    return _vcard(uid=uid, extra=extras)


def _put(
    client: TestClient,
    url: str,
    auth: dict[str, str],
    body: bytes,
    *,
    user_agent: str | None = None,
) -> Any:
    headers = {**auth, "Content-Type": "text/vcard"}
    if user_agent is not None:
        headers["User-Agent"] = user_agent
    return client.put(url, content=body, headers=headers, follow_redirects=False)


def _get(
    client: TestClient,
    url: str,
    auth: dict[str, str],
    *,
    user_agent: str | None = None,
) -> Any:
    headers = dict(auth)
    if user_agent is not None:
        headers["User-Agent"] = user_agent
    return client.get(url, headers=headers, follow_redirects=False)


def _x_prop_names(text: str) -> set[str]:
    names: set[str] = set()
    for line in text.splitlines():
        if line.startswith("X-"):
            names.add(line.split(":", 1)[0].split(";", 1)[0])
    return names


def _drop_lines(raw: bytes, prefixes: tuple[bytes, ...]) -> bytes:
    kept: list[bytes] = []
    for line in raw.splitlines():
        upper = line.upper()
        if any(upper.startswith(prefix) for prefix in prefixes):
            continue
        kept.append(line)
    return b"\n".join(kept) + b"\n"


def test_compat_twenty_roundtrips_keep_categories_x_props_and_photo(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    original = _full_card(uid)
    hidden = _x_prop_names(original.decode("utf-8"))
    created = _put(dav_client, _dav_url(username, href), dav_auth_header, original)
    assert created.status_code == 201

    for _ in range(20):
        projected = _get(
            dav_client,
            _compat_url(username, href),
            dav_auth_header,
            user_agent=_ANDROID_UA,
        )
        assert projected.status_code == 200
        assert "CATEGORIES:work" in projected.text.replace("\r\n", "\n")
        assert "PHOTO" not in projected.text
        assert not any(name in projected.text for name in _X_PROP_NAMES)
        echoed = _put(
            dav_client,
            _compat_url(username, href),
            dav_auth_header,
            projected.content,
            user_agent=_ANDROID_UA,
        )
        assert echoed.status_code == 204

    full = _get(dav_client, _dav_url(username, href), dav_auth_header)
    assert full.status_code == 200
    assert "CATEGORIES:work" in full.text.replace("\r\n", "\n")
    assert "PHOTO" in full.text
    assert _x_prop_names(full.text) >= hidden


def test_full_put_missing_categories_is_real_delete(
    dav_client: TestClient,
    dav_account: tuple[str, str],
    dav_auth_header: dict[str, str],
) -> None:
    username, _password = dav_account
    href = _href()
    uid = _uid()
    original = _full_card(uid)
    created = _put(dav_client, _dav_url(username, href), dav_auth_header, original)
    assert created.status_code == 201

    missing = _drop_lines(original, (b"CATEGORIES",))
    updated = _put(dav_client, _dav_url(username, href), dav_auth_header, missing)
    assert updated.status_code == 204

    full = _get(dav_client, _dav_url(username, href), dav_auth_header)
    assert full.status_code == 200
    assert "CATEGORIES" not in full.text
    assert "PHOTO" in full.text
    for name in _X_PROP_NAMES:
        assert name in full.text
