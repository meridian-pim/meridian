"""error_log sink：阈值与 source 解析（无库）。"""

from __future__ import annotations

from meridian.core.logging import (
    _error_log_persist_processor,
    _level_number,
    _resolve_source_and_plugin,
    bind_error_log_session_factory,
    configure_logging,
)


def test_resolve_source_infers_plugin_from_job_name() -> None:
    source, plugin_id = _resolve_source_and_plugin({"job_name": "plugin.example.tick"})
    assert source == "plugin"
    assert plugin_id == "example"


def test_resolve_source_defaults_to_system() -> None:
    source, plugin_id = _resolve_source_and_plugin({"event": "boom"})
    assert source == "system"
    assert plugin_id is None


def test_level_number_accepts_structlog_names() -> None:
    assert _level_number("error") == 40
    assert _level_number("WARNING") == 30
    assert _level_number("warn") == 30


def test_processor_skips_when_factory_unbound() -> None:
    bind_error_log_session_factory(None)
    configure_logging(log_level="DEBUG", log_format="json", error_log_level="ERROR")
    event = {"event": "x", "level": "error", "logger": "t"}
    out = _error_log_persist_processor(None, "error", event)
    assert out is event
