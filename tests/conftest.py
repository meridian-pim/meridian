"""全局测试 fixture。

数据库相关的 fixture（引擎、事务回滚、HTTP client）在 Phase 0 的 0.3/0.6 节补齐。
集成测试使用真实 PostgreSQL，不使用 SQLite 替身 —— 我们重度依赖 tsvector、
tstzrange、JSONB 与部分唯一索引，SQLite 上通过的测试没有意义。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from meridian.core.clock import FrozenClock
from meridian.core.config import Settings, get_settings

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def settings() -> Iterator[Settings]:
    """不依赖 .env 的确定性配置。"""
    get_settings.cache_clear()
    yield Settings(
        database_url="postgresql+asyncpg://meridian:meridian@localhost:5432/meridian_test",
        app_secret="0" * 64,
        base_url="https://meridian.test",
        default_tzid="Asia/Shanghai",
        log_format="console",
        log_level="DEBUG",
    )
    get_settings.cache_clear()


@pytest.fixture
def frozen_clock() -> FrozenClock:
    """固定在 2026-08-17 10:45 +08:00 —— 与 README 里 Widget 示意图一致。"""
    return FrozenClock(datetime(2026, 8, 17, 10, 45, tzinfo=ZoneInfo("Asia/Shanghai")))


@pytest.fixture
def ics_fixture() -> Callable[[str], bytes]:
    """按文件名读取 tests/fixtures/ics 下的样本，保留原始 CRLF。"""

    def _read(name: str) -> bytes:
        return (FIXTURES / "ics" / name).read_bytes()

    return _read


@pytest.fixture
def vcf_fixture() -> Callable[[str], bytes]:
    def _read(name: str) -> bytes:
        return (FIXTURES / "vcf" / name).read_bytes()

    return _read
