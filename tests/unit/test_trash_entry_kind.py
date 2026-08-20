"""回收站条目类型必须覆盖到 Meridian 没有视图的组件类型。

不按类型过滤时，``TrashService.list`` 会列出该用户**全部**软删资源。DAV 客户端可以
PUT 一条 ``VJOURNAL``（集合的 ``supported_components`` 允许），它被软删后就会出现在
这个列表里。如果 ``TrashEntryOut.type`` 只认 event/task/contact，一条 VJOURNAL 会让
整页响应校验失败——不是那一行降级，是整个回收站 500。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from meridian.api.v1.trash import _item

pytestmark = pytest.mark.unit


def _row(component_type: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=1,
        component_type=component_type,
        uid="u-1",
        href="/dav/calendars/loong/work/u-1.ics",
        collection_id=2,
        deleted_at=None,
        etag="e-1",
    )


@pytest.mark.parametrize(
    ("component_type", "expected"),
    [
        ("VEVENT", "event"),
        ("VTODO", "task"),
        ("VCARD", "contact"),
        ("VJOURNAL", "journal"),
    ],
)
def test_known_component_types_map_to_ui_kinds(component_type: str, expected: str) -> None:
    assert _item(_row(component_type), None).type == expected


@pytest.mark.parametrize("component_type", ["VFREEBUSY", "VAVAILABILITY", "X-WEIRD"])
def test_unknown_component_types_degrade_instead_of_raising(component_type: str) -> None:
    # 兜底成 other，而不是把原始组件名塞进 Literal 从而抛 ValidationError。
    assert _item(_row(component_type), None).type == "other"
