"""client_token 幂等认领。

事务边界：调用方持有 session。``claim`` / ``bind`` 只 flush，不 commit。
同一 ``(user_id, scope, client_token)`` 在创建完成前最多一条 in-flight 行
（``resource_id`` 为 NULL）；绑定后重复 claim 返回已有 ``resource_id``。
"""

from __future__ import annotations

import hashlib
import re
from typing import cast

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ConflictError, InvalidPayloadError, NotFoundError
from meridian.db.models.idempotency import IdempotencyKey

_SCOPE_RE = re.compile(r"[a-z][a-z0-9_]*")


def _validate_scope_and_token(*, scope: str, client_token: str) -> None:
    if not client_token:
        raise InvalidPayloadError("client_token 不能为空")
    if _SCOPE_RE.fullmatch(scope) is None:
        raise InvalidPayloadError("非法 scope", scope=scope)


async def _get_key(
    session: AsyncSession,
    *,
    user_id: int,
    scope: str,
    client_token: str,
) -> IdempotencyKey | None:
    return cast(
        IdempotencyKey | None,
        await session.scalar(
            select(IdempotencyKey).where(
                IdempotencyKey.user_id == user_id,
                IdempotencyKey.scope == scope,
                IdempotencyKey.client_token == client_token,
            )
        ),
    )


class IdempotencyService:
    """client_token 幂等认领。

    事务边界：方法接收 session，只 flush，不 commit。
    """

    async def reserve_once(
        self, session: AsyncSession, *, user_id: int, scope: str, client_token: str
    ) -> None:
        """工时等非 DAV 创建使用一次性请求号。重放一律报冲突，不返回旧结果。"""
        if not client_token.strip() or len(client_token) > 256:
            raise InvalidPayloadError("请提供有效的请求号")
        digest = hashlib.sha256(client_token.encode()).hexdigest()
        stmt = insert(IdempotencyKey).values(user_id=user_id, scope=scope, client_token=digest)
        if await session.scalar(stmt.on_conflict_do_nothing().returning(IdempotencyKey.id)) is None:
            raise ConflictError("请求号已使用，请先查询当前状态")

    async def claim(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        scope: str,
        client_token: str,
    ) -> int | None:
        """Try to insert a new key.

        事务边界：调用方持有 session；只 flush，不 commit。

        Returns:
            None — this call owns the claim (resource_id still NULL). Caller must
            create the resource then call bind().
            int — a previous call already bound this token to that resource_id.
                  Caller must return that resource instead of creating.

        If another in-flight claim exists (row present, resource_id NULL), raise
        ConflictError("相同 client_token 正在处理中", scope=..., client_token=...).
        """
        _validate_scope_and_token(scope=scope, client_token=client_token)
        stmt = (
            insert(IdempotencyKey)
            .values(user_id=user_id, scope=scope, client_token=client_token)
            .on_conflict_do_nothing(index_elements=["user_id", "scope", "client_token"])
            .returning(IdempotencyKey.id)
        )
        inserted_id = (await session.execute(stmt)).scalar_one_or_none()
        await session.flush()
        if inserted_id is not None:
            return None
        row = await _get_key(session, user_id=user_id, scope=scope, client_token=client_token)
        if row is None or row.resource_id is None:
            raise ConflictError(
                "相同 client_token 正在处理中",
                scope=scope,
                client_token=client_token,
            )
        return row.resource_id

    async def bind(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        scope: str,
        client_token: str,
        resource_id: int,
    ) -> None:
        """Set resource_id on the row this caller claimed. Only flush.

        事务边界：调用方持有 session；只 flush，不 commit。
        """
        _validate_scope_and_token(scope=scope, client_token=client_token)
        row = await _get_key(session, user_id=user_id, scope=scope, client_token=client_token)
        if row is None:
            raise NotFoundError(
                "idempotency key 不存在",
                scope=scope,
                client_token=client_token,
            )
        if row.resource_id is not None and row.resource_id != resource_id:
            raise ConflictError(
                "client_token 已绑定其他资源",
                scope=scope,
                client_token=client_token,
                resource_id=row.resource_id,
            )
        row.resource_id = resource_id
        await session.flush()
