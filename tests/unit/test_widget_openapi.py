"""Widget REST OpenAPI 形状。"""

from __future__ import annotations

from typing import Any

import pytest

from meridian.core.config import Settings
from meridian.main import create_app

pytestmark = pytest.mark.unit


def _spec(settings: Settings) -> dict[str, Any]:
    return create_app(settings).openapi()


def _resolve(spec: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
        resolved = spec["components"]["schemas"][ref.rsplit("/", 1)[-1]]
        assert isinstance(resolved, dict)
        return resolved
    return schema


def test_widget_today_and_session_in_openapi(settings: Settings) -> None:
    spec = _spec(settings)
    paths = spec["paths"]
    assert "/api/v1/widget/today" in paths
    assert "/api/v1/widget/session" in paths
    today = paths["/api/v1/widget/today"]["get"]["responses"]["200"]["content"]["application/json"]
    schema = _resolve(spec, today["schema"])
    props = schema["properties"]
    assert set(props) >= {
        "date",
        "now",
        "tzid",
        "writable",
        "next_event_id",
        "current_event_ids",
        "events",
        "tasks",
        "dates",
    }
    session = paths["/api/v1/widget/session"]["post"]
    assert "204" in session["responses"]
