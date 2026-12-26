"""数据库预检的纯逻辑：不连库。"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from meridian.core.config import Settings, format_bootstrap_config_error
from meridian.db.bootstrap import ALEMBIC_TABLE, DatabaseState, classify, expected_app_tables

pytestmark = pytest.mark.unit


def test_empty_when_no_app_tables_and_no_alembic() -> None:
    assert classify(set(), None, "0020") is DatabaseState.EMPTY
    assert classify({"unrelated"}, None, "0020") is DatabaseState.EMPTY


def test_incomplete_without_revision() -> None:
    assert classify({"users"}, None, "0020") is DatabaseState.INCOMPLETE
    assert classify({ALEMBIC_TABLE}, None, "0020") is DatabaseState.INCOMPLETE


def test_behind_when_revision_lags_head() -> None:
    tables = {"users", ALEMBIC_TABLE}
    assert classify(tables, "0002", "0020") is DatabaseState.BEHIND


def test_incomplete_at_head_but_missing_table() -> None:
    tables = (expected_app_tables() | {ALEMBIC_TABLE}) - {"users"}
    assert classify(set(tables), "0020head", "0020head") is DatabaseState.INCOMPLETE


def test_ready_when_head_and_all_tables() -> None:
    tables = expected_app_tables() | {ALEMBIC_TABLE}
    assert classify(set(tables), "0020head", "0020head") is DatabaseState.READY


def test_expected_app_tables_include_core() -> None:
    names = expected_app_tables()
    assert "users" in names
    assert "app_settings" in names
    assert "widget_tokens" in names
    assert "user_plugin_settings" in names
    assert ALEMBIC_TABLE not in names


def test_alembic_head_is_0044() -> None:
    from meridian.db.bootstrap import alembic_head

    assert alembic_head() == "0044"


def test_alembic_config_is_readable_with_system_encodings() -> None:
    from meridian.db.migrate import alembic_ini

    # Alembic and logging.config read this file using the platform default encoding.
    assert alembic_ini().read_bytes().isascii()


def test_format_bootstrap_config_error_missing_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("APP_SECRET", raising=False)
    with pytest.raises(ValidationError) as caught:
        Settings(_env_file=None)
    message = format_bootstrap_config_error(caught.value)
    assert "缺少" in message
    assert ".env.example" in message


def test_programmatic_migration_preserves_logging(caplog: pytest.LogCaptureFixture) -> None:
    """应用内迁移不得替换宿主 root handler 或禁用已有 logger。"""
    import io
    import logging

    from alembic import command

    from meridian.db.migrate import alembic_config

    logger = logging.getLogger("meridian.test.migration_logging")
    caplog.set_level(logging.WARNING)
    config = alembic_config(sqlalchemy_url="postgresql+asyncpg://test:test@localhost/test")
    config.output_buffer = io.StringIO()
    command.upgrade(config, "head", sql=True)
    logger.warning("migration preserved logging")
    assert "migration preserved logging" in caplog.text
    assert caplog.handler in logging.getLogger().handlers
