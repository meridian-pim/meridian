"""配置注册表里像凭据的键：HTTP 响应不得回传明文。"""

from __future__ import annotations

_SECRET_FRAGMENTS = ("password", "secret", "token", "credential", "api_key", "private_key")


def is_secret_setting_key(key: str) -> bool:
    """键名是否像口令、token、证书一类凭据。"""
    lowered = key.casefold()
    return any(fragment in lowered for fragment in _SECRET_FRAGMENTS)
