"""系统探针。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.main import create_app

pytestmark = pytest.mark.integration


def test_ready_returns_200(integration_settings: Settings, migrated_database: None) -> None:
    with TestClient(create_app(integration_settings)) as client:
        response = client.get("/ready")
        assert response.status_code == 200
        assert response.json()["database"] == "ok"
        assert client.get("/health").status_code == 200
