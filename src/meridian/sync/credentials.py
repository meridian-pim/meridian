"""外部源凭证加解密。

密钥由 ``APP_SECRET`` 经 HKDF-SHA256 派生，密文为 AES-GCM。
明文与密文不得写入日志、API 或异常消息。
"""

from __future__ import annotations

import base64
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from meridian.core.errors import InvalidPayloadError

VERSION = 1
NONCE_SIZE = 12
KEY_SIZE = 32
HKDF_INFO = b"meridian.external-credentials.v1"
HKDF_SALT = b"meridian.external-credentials"

PLUGIN_HKDF_INFO = b"meridian.plugin-credentials.v1"
PLUGIN_HKDF_SALT = b"meridian.plugin-credentials"
PLUGIN_ENCRYPT_PREFIX = "enc:v1:"

_GCM_TAG_SIZE = 16
_MIN_BLOB = 1 + NONCE_SIZE + _GCM_TAG_SIZE
_DECRYPT_FAILED = "无法解密外部源凭证"
_PLUGIN_DECRYPT_FAILED = "无法解密插件凭据"


def derive_key(
    app_secret: str,
    salt: bytes = HKDF_SALT,
    info: bytes = HKDF_INFO,
) -> bytes:
    """用 HKDF-SHA256 从 APP_SECRET 派生 32 字节 AES 密钥。"""
    return HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_SIZE,
        salt=salt,
        info=info,
    ).derive(app_secret.encode("utf-8"))


def encrypt_secret(
    plaintext: str,
    *,
    app_secret: str,
    salt: bytes = HKDF_SALT,
    info: bytes = HKDF_INFO,
) -> bytes:
    """AES-GCM 加密。返回 version | nonce | ciphertext+tag。允许空字符串。"""
    nonce = secrets.token_bytes(NONCE_SIZE)
    ciphertext = AESGCM(derive_key(app_secret, salt=salt, info=info)).encrypt(
        nonce, plaintext.encode("utf-8"), None
    )
    return bytes((VERSION,)) + nonce + ciphertext


def decrypt_secret(
    blob: bytes,
    *,
    app_secret: str,
    salt: bytes = HKDF_SALT,
    info: bytes = HKDF_INFO,
    _error_message: str = _DECRYPT_FAILED,
) -> str:
    """解密 ``encrypt_secret`` 的输出。版本未知、过短或被篡改时抛 ``InvalidPayloadError``。"""
    if len(blob) < _MIN_BLOB or blob[0] != VERSION:
        raise InvalidPayloadError(_error_message)
    nonce = blob[1 : 1 + NONCE_SIZE]
    ciphertext = blob[1 + NONCE_SIZE :]
    try:
        plaintext = AESGCM(derive_key(app_secret, salt=salt, info=info)).decrypt(
            nonce, ciphertext, None
        )
    except InvalidTag:
        raise InvalidPayloadError(_error_message) from None
    try:
        return plaintext.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidPayloadError(_error_message) from None


def reencrypt_secret(blob: bytes, *, old_secret: str, new_secret: str) -> bytes:
    """用旧密钥解密再用新密钥加密；不写文件。"""
    plaintext = decrypt_secret(blob, app_secret=old_secret)
    return encrypt_secret(plaintext, app_secret=new_secret)


def encrypt_plugin_setting(plaintext: str, *, app_secret: str) -> str:
    """AES-GCM 加密插件凭据，返回带版本前缀的字符串，便于存入 JSONB。"""
    blob = encrypt_secret(
        plaintext,
        app_secret=app_secret,
        salt=PLUGIN_HKDF_SALT,
        info=PLUGIN_HKDF_INFO,
    )
    return PLUGIN_ENCRYPT_PREFIX + base64.b64encode(blob).decode("ascii")


def decrypt_plugin_setting(stored: str, *, app_secret: str) -> str:
    """解密 ``encrypt_plugin_setting`` 的输出；无前缀时按旧明文返回。"""
    if not isinstance(stored, str) or not stored.startswith(PLUGIN_ENCRYPT_PREFIX):
        return stored
    encoded = stored[len(PLUGIN_ENCRYPT_PREFIX) :]
    try:
        blob = base64.b64decode(encoded, validate=True)
    except Exception:
        raise InvalidPayloadError(_PLUGIN_DECRYPT_FAILED) from None
    return decrypt_secret(
        blob,
        app_secret=app_secret,
        salt=PLUGIN_HKDF_SALT,
        info=PLUGIN_HKDF_INFO,
        _error_message=_PLUGIN_DECRYPT_FAILED,
    )


def reencrypt_plugin_setting(stored: str, *, old_secret: str, new_secret: str) -> str:
    """轮换插件 Secret，并将无版本前缀的已知旧明文升级为密文。"""
    if not stored.startswith(PLUGIN_ENCRYPT_PREFIX):
        return encrypt_plugin_setting(stored, app_secret=new_secret)
    plaintext = decrypt_plugin_setting(stored, app_secret=old_secret)
    return encrypt_plugin_setting(plaintext, app_secret=new_secret)
