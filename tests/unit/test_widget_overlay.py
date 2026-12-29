"""widget today 走 04 覆盖后 list；无 per-token show_original。不连 Postgres。"""

from __future__ import annotations

import inspect
from dataclasses import replace
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from fastapi import Request

from meridian.api.schemas.tasks import TaskOccurrenceOut
from meridian.api.v1 import widget as widget_mod
from meridian.api.v1._serializers import project_task_deadlines
from meridian.api.v1.widget import (
    _list_widget_tasks,
    _select_task_rows,
    _widget_events,
    _widget_tasks,
)
from meridian.db.types import SourceType
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService
from meridian.domain.events.service import EventService
from meridian.domain.overlay.schemas import OverlayOccurrenceOut, OverlayState

pytestmark = pytest.mark.unit

_TZ = ZoneInfo("Asia/Shanghai")
_TODAY_START = datetime(2026, 9, 7, 0, 0, tzinfo=_TZ)
_TODAY_END = _TODAY_START + timedelta(days=1)
_NOW = datetime(2026, 9, 7, 10, 45, tzinfo=_TZ)
_OCC_START = datetime(2026, 9, 7, 9, 0, tzinfo=_TZ)
_OCC_END = datetime(2026, 9, 7, 10, 0, tzinfo=_TZ)


def _view(
    *,
    uid: str,
    overlay: OverlayState,
    summary: str,
    component_type: str = "VEVENT",
    resource_id: int | None = None,
) -> OverlayOccurrenceOut:
    status = "CONFIRMED" if component_type == "VEVENT" else "NEEDS-ACTION"
    return OverlayOccurrenceOut(
        collection_id=5,
        uid=uid,
        resource_id=resource_id,
        recurrence_id=None,
        instance_start=_OCC_START,
        instance_end=_OCC_END,
        summary=summary,
        description=None,
        location=None,
        status=status,
        percent_complete=None,
        priority=None,
        due_utc=_OCC_START if component_type == "VTODO" else None,
        etag=None,
        component_type=component_type,
        overlay=overlay,
        overlay_rev=1,
        view_etag='"ov-1"',
        patch={"summary": summary} if overlay == "add" else {},
    )


def _task(**over: object) -> TaskOccurrenceOut:
    payload: dict[str, object] = {
        "id": 1,
        "uid": "u",
        "collection_id": 1,
        "recurrence_id": None,
        "instance_start": "2026-09-07T09:00:00+08:00",
        "instance_end": "2026-09-07T10:00:00+08:00",
        "summary": "t",
        "status": "NEEDS-ACTION",
        "tags": [],
        "etag": None,
        "location": None,
        "time_type": "zoned",
        "is_all_day": False,
        "tzid": "Asia/Shanghai",
        "is_recurring": False,
        "has_alarms": False,
        "due": None,
        "priority": 5,
        "percent_complete": None,
        "collection_name": None,
        "collection_color": None,
        "undated": False,
        "overlay": "none",
        "overlay_hidden": False,
    }
    payload.update(over)
    return TaskOccurrenceOut.model_validate(payload)


def test_listing_source_always_applies_overlay() -> None:
    events_src = inspect.getsource(widget_mod._widget_events)
    tasks_src = inspect.getsource(widget_mod._list_widget_tasks)
    today_src = inspect.getsource(widget_mod.widget_today)
    assert "list_occurrence_views" in events_src
    assert "user_id=int(user.id)" in tasks_src
    assert "apply_overlay=True" in events_src
    assert "apply_overlay=True" in tasks_src
    assert "show_original" not in events_src
    assert "show_original" not in tasks_src
    assert "show_original" not in today_src
    assert "apply_overlay=False" not in events_src
    assert "apply_overlay=False" not in tasks_src
    assert "list_occurrence_page" in events_src
    assert "list_occurrence_page" in tasks_src


def test_select_task_rows_keeps_overlay_add_without_resource_id() -> None:
    added = _view(
        uid="overlay-add-todo",
        overlay="add",
        summary="sidecar todo",
        component_type="VTODO",
        resource_id=None,
    )
    kept = _select_task_rows(
        [added],
        now=_NOW,
        today_start=_TODAY_START,
        today_end=_TODAY_END,
        cap=200,
    )
    assert kept == [added]


def test_widget_tasks_sorts_mixed_int_and_uid_ids() -> None:
    dav = _task(id=2, summary="dav")
    added = _task(id="uid:overlay-add", summary="add", overlay="add")
    ids = [
        item.id
        for item in _widget_tasks(
            [added, dav],
            now=_NOW,
            today_start=_TODAY_START,
            today_end=_TODAY_END,
        )
    ]
    assert ids == [2, "uid:overlay-add"]


async def test_event_and_task_listing_share_occurrences_and_honor_generated_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    async def fake_resolve(
        session: object, user: object, requested: object, *, component: str
    ) -> list[int]:
        del session, user, requested
        return [5, 6] if component == "VEVENT" else [5]

    async def fake_calendars(
        self: CollectionService, session: object, user_id: int
    ) -> list[SimpleNamespace]:
        del self, session, user_id
        return [
            SimpleNamespace(id=5, source_type=SourceType.EXTERNAL),
            SimpleNamespace(id=6, source_type=SourceType.GENERATED),
        ]

    async def fake_views(
        self: EventService,
        session: object,
        user_id: int,
        collection_ids: list[int],
        start: datetime,
        end: datetime,
        *,
        component_type: str | None = None,
        default_tzid: str,
        include_cancelled: bool = False,
        apply_overlay: bool = True,
    ) -> list[OverlayOccurrenceOut]:
        del self, session, start, end, default_tzid, include_cancelled
        calls.append(
            {
                "user_id": user_id,
                "collection_ids": collection_ids,
                "component_type": component_type,
                "apply_overlay": apply_overlay,
            }
        )
        if component_type == "VTODO":
            return [
                _view(
                    uid="overlay-add-todo",
                    overlay="add",
                    summary="sidecar todo",
                    component_type="VTODO",
                ),
                _view(
                    uid="overlay-hide-todo",
                    overlay="hide",
                    summary="hidden homework",
                    component_type="VTODO",
                ),
            ]
        return [
            _view(uid="overlay-add-event", overlay="add", summary="sidecar class"),
            _view(uid="overlay-hide-event", overlay="hide", summary="hidden school"),
        ]

    def forbid_raw(*_args: object, **_kwargs: object) -> list[object]:
        raise AssertionError("widget listing must not call list_occurrences")

    async def fake_sort_keys(session: object, user_id: int) -> None:
        del session, user_id

    monkeypatch.setattr(widget_mod, "resolve_calendar_ids", fake_resolve)
    monkeypatch.setattr(CollectionService, "list_calendars", fake_calendars)
    monkeypatch.setattr(EventService, "list_occurrence_views", fake_views)
    monkeypatch.setattr(EventService, "list_occurrences", forbid_raw)
    monkeypatch.setattr(widget_mod, "_default_task_sort_keys", fake_sort_keys)

    class _EmptyResult:
        def all(self) -> list[object]:
            return []

    class _Session:
        async def execute(self, _stmt: object) -> _EmptyResult:
            return _EmptyResult()

    request = cast(
        Request, SimpleNamespace(state=SimpleNamespace(runtime=RuntimeSettings.defaults()))
    )
    user = SimpleNamespace(id=7, default_tzid="Asia/Shanghai")
    session = _Session()

    events = await _widget_events(request, session, user, _TODAY_START, _TODAY_END)
    tasks = await _list_widget_tasks(request, session, user, _TODAY_START, _TODAY_END, _NOW)
    selected_events = await _widget_events(
        request,
        session,
        user,
        _TODAY_START,
        _TODAY_END,
        selected_calendar_ids=[6, 5],
    )

    assert calls == [
        {
            "user_id": 7,
            "collection_ids": [5],
            "component_type": "VEVENT",
            "apply_overlay": True,
        },
        {
            "user_id": 7,
            "collection_ids": [5],
            "component_type": "VTODO",
            "apply_overlay": True,
        },
        {
            "user_id": 7,
            "collection_ids": [6, 5],
            "component_type": "VEVENT",
            "apply_overlay": True,
        },
    ]

    added = next(item for item in events if item.overlay == "add")
    hidden = next(item for item in events if item.overlay == "hide")
    assert added.summary == "sidecar class"
    assert added.overlay_hidden is False
    assert added.id == "uid:overlay-add-event"
    assert hidden.summary == "hidden school"
    assert hidden.overlay_hidden is True
    assert all("raw_data" not in item.model_dump() for item in events)

    added_task = next(item for item in tasks if item.overlay == "add")
    hidden_task = next(item for item in tasks if item.overlay == "hide")
    assert added_task.summary == "sidecar todo"
    assert added_task.overlay_hidden is False
    assert hidden_task.overlay_hidden is True
    assert all("raw_data" not in item.model_dump() for item in tasks)
    assert all("raw_data" not in item.model_dump() for item in selected_events)


async def test_overlay_civil_due_survives_an_account_west_of_utc() -> None:
    """覆盖层以 UTC 零点保存纯日期，看板按当前账号时区展示同一民用日期。"""
    due = datetime.fromisoformat("2026-03-08T00:00:00+00:00")
    task = replace(
        _view(
            uid="personal", overlay="patch", summary="todo", component_type="VTODO", resource_id=1
        ),
        is_all_day=True,
        patch={"due": due.isoformat()},
        due_utc=due,
    )
    rows = await project_task_deadlines(AsyncMock(), [task], user_id=1, tzid="America/New_York")
    assert rows[0].due_utc == datetime.fromisoformat("2026-03-08T05:00:00+00:00")
    assert task.due_utc == due
