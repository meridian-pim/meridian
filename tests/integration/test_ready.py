"""系统探针。"""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from meridian.core.config import Settings
from meridian.domain.app_settings.service import cached_snapshot, prime_snapshot_cache
from meridian.main import create_app

pytestmark = pytest.mark.integration


def test_ready_returns_200(integration_settings: Settings, migrated_database: None) -> None:
    with TestClient(create_app(integration_settings)) as client:
        response = client.get("/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["database"] == "ok"
        assert body["pending_restart"] == []
        assert body["restart_strategy"] == "exit"
        assert "base_url" in body
        assert client.get("/health").status_code == 200


def test_ready_reports_pending_restart_from_changed_pool(
    integration_settings: Settings, migrated_database: None
) -> None:
    with TestClient(create_app(integration_settings)) as client:
        assert client.get("/ready").json()["pending_restart"] == []
        snapshot = cached_snapshot()
        prime_snapshot_cache(replace(snapshot, db=replace(snapshot.db, pool_size=10)))
        body = client.get("/ready").json()
        assert body["pending_restart"] == ["db.pool_size"]
