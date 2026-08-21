"""历史结构化 diff。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.history.diff import structured_diff

pytestmark = pytest.mark.unit

_OLD_EVENT = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:diff@meridian.test
DTSTAMP:20260821T054000Z
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:old title
DESCRIPTION:stay
CATEGORIES:STUDY
END:VEVENT
END:VCALENDAR
"""

_NEW_EVENT = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:diff@meridian.test
DTSTAMP:20260821T054100Z
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:new title
DESCRIPTION:stay
CATEGORIES:STUDY
X-MERIDIAN-TOPIC:number-theory
END:VEVENT
END:VCALENDAR
"""

_STAMP_ONLY = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:diff@meridian.test
DTSTAMP:20260821T054200Z
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:old title
DESCRIPTION:stay
CATEGORIES:STUDY
END:VEVENT
END:VCALENDAR
"""

_TOPIC_UPDATED = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:diff@meridian.test
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:new title
DESCRIPTION:stay
CATEGORIES:STUDY
X-MERIDIAN-TOPIC:algebra
END:VEVENT
END:VCALENDAR
"""

_OLD_TODO = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VTODO
UID:todo-diff@meridian.test
DTSTART:20260901T010000Z
DUE:20260901T020000Z
SUMMARY:homework
PRIORITY:5
END:VTODO
END:VCALENDAR
"""

_NEW_TODO = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VTODO
UID:todo-diff@meridian.test
DTSTART:20260901T010000Z
DUE:20260902T020000Z
SUMMARY:homework
PRIORITY:1
END:VTODO
END:VCALENDAR
"""

_OLD_VCARD = """BEGIN:VCARD
VERSION:3.0
UID:diff-card@meridian.test
FN:Ada Lovelace
N:Lovelace;Ada;;;
EMAIL:ada@example.test
REV:20260821T054000Z
END:VCARD
"""

_NEW_VCARD = """BEGIN:VCARD
VERSION:3.0
UID:diff-card@meridian.test
FN:Ada King
N:Lovelace;Ada;;;
EMAIL:ada@example.test
REV:20260821T054100Z
END:VCARD
"""


def test_structured_diff_detects_summary_change() -> None:
    hunks = structured_diff(_OLD_EVENT, _NEW_EVENT, "event")
    assert {"path": "SUMMARY", "old": "old title", "new": "new title"} in hunks
    assert {"path": "X-MERIDIAN-TOPIC", "old": None, "new": "number-theory"} in hunks
    paths = [hunk["path"] for hunk in hunks]
    assert "DESCRIPTION" not in paths
    assert "CATEGORIES" not in paths
    assert "DTSTAMP" not in paths


def test_structured_diff_ignores_timestamp_only_change() -> None:
    assert structured_diff(_OLD_EVENT, _STAMP_ONLY, "event") == []


def test_structured_diff_detects_x_prop_value_change() -> None:
    hunks = structured_diff(_NEW_EVENT, _TOPIC_UPDATED, "event")
    assert {"path": "X-MERIDIAN-TOPIC", "old": "number-theory", "new": "algebra"} in hunks


def test_structured_diff_todo_due_and_priority() -> None:
    hunks = structured_diff(_OLD_TODO, _NEW_TODO, "task")
    assert {"path": "DUE", "old": "20260901T020000Z", "new": "20260902T020000Z"} in hunks
    assert {"path": "PRIORITY", "old": "5", "new": "1"} in hunks
    paths = [hunk["path"] for hunk in hunks]
    assert "SUMMARY" not in paths


def test_structured_diff_vcard_fn() -> None:
    hunks = structured_diff(_OLD_VCARD, _NEW_VCARD, "contact")
    assert hunks == [{"path": "FN", "old": "Ada Lovelace", "new": "Ada King"}]


def test_structured_diff_rejects_unknown_kind() -> None:
    with pytest.raises(InvalidPayloadError):
        structured_diff(_OLD_EVENT, _NEW_EVENT, "note")
