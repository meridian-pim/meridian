"""Widget 聚合 REST pydantic 模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from meridian.api.schemas.events import EventOccurrenceOut
from meridian.api.schemas.tasks import TaskOccurrenceOut
from meridian.domain.users.service import LocalePreference


class WidgetSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1)


class WidgetDateOccurrence(EventOccurrenceOut):
    """Highlights 窗口内的一条派生事件，带 summary 与 generated_kind。"""

    generated_kind: str | None = None


class WidgetTodayOut(BaseModel):
    date: str
    now: str
    tzid: str
    locale_preference: LocalePreference
    writable: bool
    next_event_id: int | str | None
    current_event_ids: list[int | str]
    events: list[EventOccurrenceOut]
    tasks: list[TaskOccurrenceOut]
    dates: list[WidgetDateOccurrence]
