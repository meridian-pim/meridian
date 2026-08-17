"""JobService 退避间隔：纯函数，不连库。"""

from __future__ import annotations

import pytest

from meridian.core.job_registry import JobDescriptor
from meridian.domain.jobs.service import _backoff_seconds

pytestmark = pytest.mark.unit


def _descriptor(*, backoff: tuple[int, ...]) -> JobDescriptor:
    return JobDescriptor(
        name="test.backoff_math",
        title="backoff",
        description="",
        backoff_seconds=backoff,
    )


def test_backoff_indexes_attempts_and_clamps_to_last() -> None:
    descriptor = _descriptor(backoff=(1, 2, 3))
    assert _backoff_seconds(descriptor, 1) == 1
    assert _backoff_seconds(descriptor, 2) == 2
    assert _backoff_seconds(descriptor, 3) == 3
    assert _backoff_seconds(descriptor, 4) == 3
    assert _backoff_seconds(descriptor, 0) == 1


def test_backoff_empty_tuple_defaults_to_thirty() -> None:
    assert _backoff_seconds(_descriptor(backoff=()), 1) == 30
    assert _backoff_seconds(_descriptor(backoff=()), 9) == 30
