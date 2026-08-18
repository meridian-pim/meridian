"""MCP token 明文格式：Crockford Base32 与 parse。"""

from __future__ import annotations

import pytest

from meridian.domain.mcp_tokens.schemas import (
    decode_crockford,
    encode_crockford,
    format_mcp_token,
    parse_mcp_token,
)

pytestmark = pytest.mark.unit


def test_crockford_roundtrip() -> None:
    assert encode_crockford(0) == "0"
    assert encode_crockford(1) == "1"
    assert encode_crockford(31) == "z"
    assert encode_crockford(32) == "10"
    for value in (0, 1, 31, 32, 33, 1024, 2**40 + 7):
        assert decode_crockford(encode_crockford(value)) == value


def test_crockford_rejects_invalid() -> None:
    with pytest.raises(ValueError, match="非负"):
        encode_crockford(-1)
    with pytest.raises(ValueError, match="为空"):
        decode_crockford("")
    with pytest.raises(ValueError, match="非法"):
        decode_crockford("ilo")


def test_parse_valid_token() -> None:
    token = format_mcp_token(42, "secret-with_underscores")
    assert token == "mrd_1a_secret-with_underscores"
    parsed = parse_mcp_token(token)
    assert parsed == (42, "secret-with_underscores")


@pytest.mark.parametrize(
    "raw",
    [
        "xxx_1_secret",
        "mrd",
        "mrd_",
        "mrd_1",
        "mrd__secret",
        "mrd_1_",
        "mrd_ilo_secret",
        "mrd_u_secret",
        "mrd_1U2_secret",
        "mrd_A_secret",
    ],
)
def test_parse_rejects_malformed(raw: str) -> None:
    assert parse_mcp_token(raw) is None
