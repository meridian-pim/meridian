"""JobService 退避间隔与入队 payload 校验：纯函数，不连库。"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from meridian.core.errors import InvalidJobError
from meridian.core.job_registry import JobDescriptor
from meridian.domain.jobs.service import (
    _backoff_seconds,
    _is_json_friendly,
    _validate_enqueue_payload,
)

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


def test_validate_enqueue_payload_rejects_reserved_keys() -> None:
    for key in ("_trigger", "_actor_id", "_resume"):
        with pytest.raises(InvalidJobError, match=key):
            _validate_enqueue_payload("test.payload", {key: "x"})


def test_validate_enqueue_payload_rejects_non_json_values() -> None:
    for value in (datetime(2026, 8, 18, tzinfo=UTC), b"bytes", float("inf")):
        with pytest.raises(InvalidJobError, match="JSON"):
            _validate_enqueue_payload("test.payload", {"field": value})


def test_validate_enqueue_payload_accepts_nested_json_types() -> None:
    _validate_enqueue_payload(
        "test.payload",
        {
            "nested": {"a": 1, "b": [True, None, "x", 1.5]},
            "list": [1, {"k": "v"}],
        },
    )


def test_is_json_friendly_true_for_json_types() -> None:
    assert _is_json_friendly(None) is True
    assert _is_json_friendly(True) is True
    assert _is_json_friendly(False) is True
    assert _is_json_friendly(0) is True
    assert _is_json_friendly(1.5) is True
    assert _is_json_friendly("ok") is True
    assert _is_json_friendly([None, True, 1, 1.5, "x"]) is True
    assert _is_json_friendly({"a": 1, "b": [False, None]}) is True


def test_is_json_friendly_false_for_datetime_bytes_object() -> None:
    assert _is_json_friendly(datetime(2026, 8, 18, tzinfo=UTC)) is False
    assert _is_json_friendly(b"bytes") is False
    assert _is_json_friendly(object()) is False
