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
DTSTART:20260901T010000Z
DTEND:20260901T020000Z
SUMMARY:new title
DESCRIPTION:stay
CATEGORIES:STUDY
X-MERIDIAN-TOPIC:number-theory
END:VEVENT
END:VCALENDAR
"""

_OLD_VCARD = """BEGIN:VCARD
VERSION:3.0
UID:diff-card@meridian.test
FN:Ada Lovelace
N:Lovelace;Ada;;;
EMAIL:ada@example.test
END:VCARD
"""

_NEW_VCARD = """BEGIN:VCARD
VERSION:3.0
UID:diff-card@meridian.test
FN:Ada King
N:Lovelace;Ada;;;
EMAIL:ada@example.test
END:VCARD
"""


def test_structured_diff_detects_summary_change() -> None:
    hunks = structured_diff(_OLD_EVENT, _NEW_EVENT, "event")
    assert {"path": "SUMMARY", "old": "old title", "new": "new title"} in hunks
    assert {"path": "X-MERIDIAN-TOPIC", "old": None, "new": "number-theory"} in hunks
    paths = [hunk["path"] for hunk in hunks]
    assert "DESCRIPTION" not in paths
    assert "CATEGORIES" not in paths


def test_structured_diff_vcard_fn() -> None:
    hunks = structured_diff(_OLD_VCARD, _NEW_VCARD, "contact")
    assert hunks == [{"path": "FN", "old": "Ada Lovelace", "new": "Ada King"}]


def test_structured_diff_rejects_unknown_kind() -> None:
    with pytest.raises(InvalidPayloadError):
        structured_diff(_OLD_EVENT, _NEW_EVENT, "note")
