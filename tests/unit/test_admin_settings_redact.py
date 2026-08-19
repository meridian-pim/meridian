"""配置注册表凭据键识别。"""

from __future__ import annotations

import pytest

from meridian.core.settings_registry import REGISTRY
from meridian.domain.app_settings.redact import is_secret_setting_key
from meridian.domain.app_settings.runtime import RuntimeSettings

pytestmark = pytest.mark.unit


def test_secret_key_heuristic_matches_credential_names() -> None:
    assert is_secret_setting_key("sync.password")
    assert is_secret_setting_key("external.api_token")
    assert is_secret_setting_key("dav.credential")
    assert not is_secret_setting_key("dav.debug_log")
    assert not is_secret_setting_key("server.base_url")
    assert not is_secret_setting_key("mcp.enabled")


def test_current_registry_has_no_secret_keys() -> None:
    RuntimeSettings.defaults()
    registered = REGISTRY.keys()
    secrets = [key for key in registered if is_secret_setting_key(key)]
    assert secrets == []
