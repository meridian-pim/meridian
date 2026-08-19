"""优先级档位与前端 ``priority.ts`` 边界一致。"""

from __future__ import annotations

import pytest

from meridian.api.v1._serializers import priority_band

pytestmark = pytest.mark.unit


def test_priority_band_matches_frontend_boundaries() -> None:
    assert priority_band(None) == "none"
    assert priority_band(0) == "none"
    assert priority_band(1) == "high"
    assert priority_band(4) == "high"
    assert priority_band(5) == "medium"
    assert priority_band(6) == "low"
    assert priority_band(9) == "low"
    # 前端对 1–9 以外的正数也归 low，服务端同样兜住投影脏值。
    assert priority_band(10) == "low"
