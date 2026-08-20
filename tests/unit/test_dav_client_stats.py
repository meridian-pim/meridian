"""进程内 DAV User-Agent 聚合：截断、基数上限。"""

from __future__ import annotations

import pytest

from meridian.dav.client_stats import get_aggregator, record_hit, reset_client_stats
from meridian.domain.dav_clients.service import (
    MAX_CARDINALITY,
    MAX_UA_LENGTH,
    OVERFLOW_UA,
    normalize_user_agent,
)

pytestmark = pytest.mark.unit


def test_normalize_user_agent_caps_length() -> None:
    assert normalize_user_agent(None) == ""
    assert normalize_user_agent("iOS/18") == "iOS/18"
    long = "A" * (MAX_UA_LENGTH + 50)
    clipped = normalize_user_agent(long)
    assert clipped == "A" * MAX_UA_LENGTH
    assert "[truncated]" not in clipped


def test_aggregator_bounds_cardinality() -> None:
    reset_client_stats()
    agg = get_aggregator()
    for index in range(MAX_CARDINALITY + 40):
        record_hit(f"hostile/{index}")
    snapshot = agg.buffer_snapshot()
    assert len(snapshot) <= MAX_CARDINALITY + 1
    assert OVERFLOW_UA in snapshot
    assert snapshot[OVERFLOW_UA] >= 40
    reset_client_stats()
