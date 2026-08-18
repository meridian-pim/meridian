"""外部源凭证 AES-GCM 加解密。"""

from __future__ import annotations

import pytest

from meridian.core.errors import InvalidPayloadError
from meridian.sync.credentials import decrypt_secret, encrypt_secret, reencrypt_secret

pytestmark = pytest.mark.unit

_SECRET = "unit-test-app-secret-32chars-min"
_OTHER = "unit-test-other-secret-32chars--"
_PASSWORD = "caldav-password-must-not-leak"


def test_encrypt_decrypt_round_trip() -> None:
    blob = encrypt_secret(_PASSWORD, app_secret=_SECRET)
    assert decrypt_secret(blob, app_secret=_SECRET) == _PASSWORD


def test_encrypt_empty_string() -> None:
    blob = encrypt_secret("", app_secret=_SECRET)
    assert decrypt_secret(blob, app_secret=_SECRET) == ""


def test_ciphertext_version_and_length() -> None:
    blob = encrypt_secret(_PASSWORD, app_secret=_SECRET)
    assert blob.startswith(b"\x01")
    assert len(blob) > 1 + 12


def test_different_secret_cannot_decrypt() -> None:
    blob = encrypt_secret(_PASSWORD, app_secret=_SECRET)
    with pytest.raises(InvalidPayloadError, match="无法解密外部源凭证") as exc_info:
        decrypt_secret(blob, app_secret=_OTHER)
    assert _PASSWORD not in str(exc_info.value)
    assert _PASSWORD not in exc_info.value.message


def test_tampered_ciphertext_raises() -> None:
    blob = bytearray(encrypt_secret(_PASSWORD, app_secret=_SECRET))
    blob[-1] ^= 0x01
    with pytest.raises(InvalidPayloadError, match="无法解密外部源凭证") as exc_info:
        decrypt_secret(bytes(blob), app_secret=_SECRET)
    assert _PASSWORD not in str(exc_info.value)
    assert _PASSWORD not in exc_info.value.message


def test_unknown_version_raises() -> None:
    blob = bytearray(encrypt_secret(_PASSWORD, app_secret=_SECRET))
    blob[0] = 2
    with pytest.raises(InvalidPayloadError, match="无法解密外部源凭证") as exc_info:
        decrypt_secret(bytes(blob), app_secret=_SECRET)
    assert _PASSWORD not in str(exc_info.value)


def test_too_short_blob_raises() -> None:
    with pytest.raises(InvalidPayloadError, match="无法解密外部源凭证") as exc_info:
        decrypt_secret(b"\x01" + b"\x00" * 12, app_secret=_SECRET)
    assert _PASSWORD not in str(exc_info.value)
    with pytest.raises(InvalidPayloadError):
        decrypt_secret(b"", app_secret=_SECRET)


def test_reencrypt_then_decrypt_with_new_secret() -> None:
    blob = encrypt_secret(_PASSWORD, app_secret=_SECRET)
    rotated = reencrypt_secret(blob, old_secret=_SECRET, new_secret=_OTHER)
    assert decrypt_secret(rotated, app_secret=_OTHER) == _PASSWORD
    with pytest.raises(InvalidPayloadError):
        decrypt_secret(rotated, app_secret=_SECRET)
