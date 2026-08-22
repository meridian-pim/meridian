"""SSE live endpoint auth."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_live_requires_auth(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/live")
    assert response.status_code == 401
