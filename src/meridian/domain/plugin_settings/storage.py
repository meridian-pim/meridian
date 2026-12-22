"""插件命名空间的持久存储和用户运行摘要。

值以明文 JSON 存储，不适合密码、令牌等秘密；凭据应使用插件设置的 secret。
插件与宿主同进程，本服务按传入身份限定查询，并不提供进程级沙箱。
调用者负责绑定可信插件身份、授权用户，并提交或回滚会话。
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.db.models.plugin_storage import PluginStorage, UserPluginRunState, UserPluginStorage

_PLUGIN_ID = re.compile(r"[a-z][a-z0-9_]*\Z")
_KEY = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}\Z")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_MAX_VALUE_BYTES = 65536


def _key(key: str) -> None:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError("插件存储键格式无效")


def _user(user_id: int) -> None:
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("插件存储用户 ID 无效")


def _validate_json(value: object, parents: set[int]) -> None:
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("插件存储值不能包含 NUL")
    elif isinstance(value, (dict, list, tuple)):
        identity = id(value)
        if identity in parents:
            raise ValueError("插件存储值不能包含循环引用")
        parents.add(identity)
        try:
            if isinstance(value, dict):
                for key, item in value.items():
                    if not isinstance(key, str):
                        raise ValueError("插件存储对象的键必须为字符串")
                    _validate_json(key, parents)
                    _validate_json(item, parents)
            else:
                for item in value:
                    _validate_json(item, parents)
        finally:
            parents.remove(identity)


def _value(value: object) -> None:
    try:
        _validate_json(value, set())
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError) as exc:
        raise ValueError("插件存储值必须是有效 JSON") from exc
    if len(encoded) > _MAX_VALUE_BYTES:
        raise ValueError("插件存储值超过大小上限")


class PluginStorageService:
    """绑定插件 ID，提供实例级、用户级存储与运行摘要。"""

    def __init__(self, plugin_id: str) -> None:
        """绑定宿主确认的插件 ID。"""
        if not isinstance(plugin_id, str) or not _PLUGIN_ID.fullmatch(plugin_id):
            raise ValueError("插件 ID 格式无效")
        self._plugin_id = plugin_id

    async def get_instance(self, session: AsyncSession, key: str, default: Any = None) -> Any:
        """读取实例级键，不存在时返回 default。"""
        _key(key)
        row = await session.get(PluginStorage, (self._plugin_id, key), populate_existing=True)
        return default if row is None else row.value

    async def set_instance(self, session: AsyncSession, key: str, value: object) -> None:
        """写入实例级 JSON 值；不会提交事务。"""
        _key(key)
        _value(value)
        stmt = insert(PluginStorage).values(plugin_id=self._plugin_id, key=key, value=value)
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[PluginStorage.plugin_id, PluginStorage.key],
                set_={"value": stmt.excluded.value, "updated_at": func.now()},
            )
        )

    async def delete_instance(self, session: AsyncSession, key: str) -> None:
        """删除实例级键。"""
        _key(key)
        await session.execute(
            delete(PluginStorage).where(
                PluginStorage.plugin_id == self._plugin_id, PluginStorage.key == key
            )
        )

    async def get_user(
        self, session: AsyncSession, user_id: int, key: str, default: Any = None
    ) -> Any:
        """读取指定用户的插件键，不存在时返回 default。"""
        _user(user_id)
        _key(key)
        row = await session.get(
            UserPluginStorage, (self._plugin_id, user_id, key), populate_existing=True
        )
        return default if row is None else row.value

    async def set_user(self, session: AsyncSession, user_id: int, key: str, value: object) -> None:
        """写入指定用户的插件 JSON 值；不会提交事务。"""
        _user(user_id)
        _key(key)
        _value(value)
        stmt = insert(UserPluginStorage).values(
            plugin_id=self._plugin_id, user_id=user_id, key=key, value=value
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[
                    UserPluginStorage.plugin_id,
                    UserPluginStorage.user_id,
                    UserPluginStorage.key,
                ],
                set_={"value": stmt.excluded.value, "updated_at": func.now()},
            )
        )

    async def delete_user(self, session: AsyncSession, user_id: int, key: str) -> None:
        """删除指定用户的插件键。"""
        _user(user_id)
        _key(key)
        await session.execute(
            delete(UserPluginStorage).where(
                UserPluginStorage.plugin_id == self._plugin_id,
                UserPluginStorage.user_id == user_id,
                UserPluginStorage.key == key,
            )
        )

    @staticmethod
    async def list_run_states(
        session: AsyncSession, user_id: int, plugin_ids: list[str]
    ) -> dict[str, UserPluginRunState]:
        """为宿主一次读取本人可见插件的运行摘要。"""
        _user(user_id)
        rows = await session.scalars(
            select(UserPluginRunState).where(
                UserPluginRunState.user_id == user_id,
                UserPluginRunState.plugin_id.in_(plugin_ids),
            )
        )
        return {row.plugin_id: row for row in rows}

    async def get_run_state(self, session: AsyncSession, user_id: int) -> UserPluginRunState | None:
        """读取指定用户最近一次运行摘要。"""
        _user(user_id)
        return await session.get(
            UserPluginRunState, (self._plugin_id, user_id), populate_existing=True
        )

    async def record_run(
        self,
        session: AsyncSession,
        user_id: int,
        *,
        success: bool,
        error_code: str | None = None,
        counts: dict[str, int] | None = None,
    ) -> None:
        """记录完成的运行；失败保留上次成功时间，不保存异常文本。"""
        _user(user_id)
        if not isinstance(success, bool):
            raise ValueError("运行结果必须为布尔值")
        if (success and error_code is not None) or (not success and error_code is None):
            raise ValueError("成功不得包含错误代码，失败必须包含错误代码")
        if error_code is not None and (
            not isinstance(error_code, str) or not _CODE.fullmatch(error_code)
        ):
            raise ValueError("错误代码格式无效")
        if counts is None:
            counts = {}
        if (
            not isinstance(counts, dict)
            or len(counts) > 32
            or any(
                not isinstance(k, str)
                or not _CODE.fullmatch(k)
                or isinstance(v, bool)
                or not isinstance(v, int)
                or not 0 <= v <= 2**31 - 1
                for k, v in counts.items()
            )
        ):
            raise ValueError("运行结果计数无效")
        stmt = insert(UserPluginRunState).values(
            plugin_id=self._plugin_id,
            user_id=user_id,
            last_attempt_at=func.statement_timestamp(),
            last_success_at=func.statement_timestamp() if success else None,
            error_code=error_code,
            counts=counts,
        )
        current = UserPluginRunState
        incoming = stmt.excluded
        newest = incoming.last_attempt_at >= current.last_attempt_at
        update = {
            "last_attempt_at": func.greatest(current.last_attempt_at, incoming.last_attempt_at),
            "last_success_at": func.greatest(current.last_success_at, incoming.last_success_at),
            "error_code": case((newest, incoming.error_code), else_=current.error_code),
            "counts": case((newest, incoming.counts), else_=current.counts),
        }
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[current.plugin_id, current.user_id],
                set_=update,
            )
        )
