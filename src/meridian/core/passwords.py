"""argon2id 密码哈希。

用户登录密码与 DAV 应用密码都走这里。哈希在应用层完成，密钥不进数据库。
CPU 密集，异步调用方应使用 ``asyncio.to_thread``。
"""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# argon2-cffi 默认即 argon2id；时间/内存参数保持库默认，避免自己调参踩坑。
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    if not password:
        msg = "密码不能为空"
        raise ValueError(msg)
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
