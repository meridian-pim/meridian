"""Widget token 明文格式、CIDR 白名单与 parse。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.domain.widget_tokens.schemas import (
    client_ip_allowed,
    format_widget_token,
    normalize_allowed_cidrs,
    parse_widget_token,
    widget_token_prefix,
)

pytestmark = pytest.mark.unit


def test_parse_valid_token() -> None:
    token = format_widget_token(42, "secret-with_underscores")
    assert token == "wdg_1a_secret-with_underscores"
    parsed = parse_widget_token(token)
    assert parsed == (42, "secret-with_underscores")
    assert widget_token_prefix(42) == "wdg_1a"


@pytest.mark.parametrize(
    "raw",
    [
        "mrd_1_secret",
        "xxx_1_secret",
        "wdg",
        "wdg_",
        "wdg_1",
        "wdg__secret",
        "wdg_1_",
        "wdg_ilo_secret",
        "wdg_u_secret",
        "wdg_1U2_secret",
        "wdg_A_secret",
    ],
)
def test_parse_rejects_malformed_and_mcp_prefix(raw: str) -> None:
    assert parse_widget_token(raw) is None


def test_normalize_allowed_cidrs() -> None:
    assert normalize_allowed_cidrs(None) == ""
    assert normalize_allowed_cidrs("  ") == ""
    assert normalize_allowed_cidrs("10.0.0.1") == "10.0.0.1/32"
    assert normalize_allowed_cidrs("10.0.0.0/8, 192.168.1.0/24") == "10.0.0.0/8,192.168.1.0/24"
    with pytest.raises(InvalidPayloadError, match="CIDR"):
        normalize_allowed_cidrs("not-a-cidr")


def test_client_ip_allowed() -> None:
    assert client_ip_allowed("", None) is True
    assert client_ip_allowed("", "8.8.8.8") is True
    assert client_ip_allowed("10.0.0.0/8", None) is False
    assert client_ip_allowed("10.0.0.0/8", "10.1.2.3") is True
    assert client_ip_allowed("10.0.0.0/8", "11.0.0.1") is False
    assert client_ip_allowed("10.0.0.0/8", "not-an-ip") is False
