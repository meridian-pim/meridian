"""回收站输出模型的 JSON 形状。"""

from __future__ import annotations

import pytest

from meridian.api.schemas.common import PageOut
from meridian.api.schemas.misc import TrashEntryOut

pytestmark = pytest.mark.unit


def test_trash_entry_includes_title_and_kind_literal() -> None:
    dumped = TrashEntryOut(
        id=4,
        type="event",
        title="Trash Title",
        uid="evt@test",
        href="abcd.ics",
        collection_id=1,
        deleted_at="2026-08-19T01:00:00+08:00",
        etag='"etag"',
    ).model_dump(mode="json")
    assert dumped == {
        "id": 4,
        "type": "event",
        "title": "Trash Title",
        "uid": "evt@test",
        "href": "abcd.ics",
        "collection_id": 1,
        "deleted_at": "2026-08-19T01:00:00+08:00",
        "etag": '"etag"',
    }


def test_trash_page_envelope() -> None:
    page = PageOut[TrashEntryOut](
        items=[
            TrashEntryOut(
                id=1,
                type="contact",
                title=None,
                uid=None,
                href="ab.vcf",
                collection_id=2,
                deleted_at=None,
                etag='"e"',
            )
        ],
        next_cursor=None,
    )
    dumped = page.model_dump(mode="json")
    assert dumped["next_cursor"] is None
    assert dumped["items"][0]["type"] == "contact"
    assert dumped["items"][0]["title"] is None
