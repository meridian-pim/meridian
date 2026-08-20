"""首次向导出现在 OpenAPI 里。"""

from __future__ import annotations

from typing import Any

import pytest

from meridian.core.config import Settings
from meridian.main import create_app

pytestmark = pytest.mark.unit


def test_setup_paths_are_public(settings: Settings) -> None:
    spec = create_app(settings).openapi()
    paths: dict[str, Any] = spec["paths"]
    assert "/api/v1/setup" in paths
    assert "get" in paths["/api/v1/setup"]
    assert "post" in paths["/api/v1/setup"]
    get_schema = paths["/api/v1/setup"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert get_schema.get("$ref", "").endswith("SetupStatusOut")
    post_schema = paths["/api/v1/setup"]["post"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    assert post_schema.get("$ref", "").endswith("AuthSessionOut")
