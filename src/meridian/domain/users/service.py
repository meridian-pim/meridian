"""用户与 DAV 应用密码。CLI / seed 走这里，不直接写 SQL。"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import Clock, get_clock
from meridian.core.errors import ConflictError, NotFoundError
from meridian.core.passwords import hash_password, verify_password
from meridian.db.models.user import DavCredential, User
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.collections.service import CollectionService

_USER_AGENT_MAX_LEN = 512


@dataclass(frozen=True)
class CreatedDavPassword:
    label: str
    password: str


class UserService:
    def __init__(self, collections: CollectionService | None = None) -> None:
        self._collections = collections or CollectionService()

    async def get_by_username(self, session: AsyncSession, username: str) -> User:
        stmt = select(User).where(User.username == username, User.deleted_at.is_(None))
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", username=username)
        return user

    async def create_user(
        self,
        session: AsyncSession,
        *,
        username: str,
        password: str,
        tzid: str,
        runtime: RuntimeSettings,
        display_name: str | None = None,
        email: str | None = None,
        is_admin: bool = False,
    ) -> User:
        existing = await session.scalar(
            select(User).where(User.username == username, User.deleted_at.is_(None))
        )
        if existing is not None:
            raise ConflictError("用户名已存在", username=username)
        user = User(
            username=username,
            display_name=display_name or username,
            email=email,
            password_hash=await asyncio.to_thread(hash_password, password),
            is_admin=is_admin,
            default_tzid=tzid,
        )
        session.add(user)
        await session.flush()
        await self._collections.ensure_defaults(session, user.id, runtime)
        return user

    async def create_dav_password(
        self, session: AsyncSession, *, username: str, label: str
    ) -> CreatedDavPassword:
        user = await self.get_by_username(session, username)
        password = secrets.token_urlsafe(24)
        hashed = await asyncio.to_thread(hash_password, password)
        session.add(
            DavCredential(
                user_id=user.id,
                label=label,
                password_hash=hashed,
            )
        )
        await session.flush()
        return CreatedDavPassword(label=label, password=password)

    async def get_by_username_ci(self, session: AsyncSession, username: str) -> User:
        """按用户名大小写不敏感查找存活且启用的用户。

        不写库、不提交事务。用户不存在、已停用或已软删除时抛出 NotFoundError。
        """
        stmt = select(User).where(
            func.lower(User.username) == username.lower(),
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", username=username)
        return user

    async def authenticate_password(
        self, session: AsyncSession, *, username: str, password: str
    ) -> User | None:
        """用登录密码校验用户（REST 会话，不是 DAV 应用密码）。

        按用户名大小写不敏感加载用户；不存在、已停用、已软删除或密码不匹配时
        返回 None，不区分失败原因。不提交事务。
        """
        try:
            user = await self.get_by_username_ci(session, username)
        except NotFoundError:
            return None
        if await asyncio.to_thread(verify_password, password, user.password_hash):
            return user
        return None

    async def get_active(self, session: AsyncSession, user_id: int) -> User:
        """按 id 加载存活且启用的用户。不存在或已停用时抛 NotFoundError。"""
        stmt = select(User).where(
            User.id == user_id,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
        user = await session.scalar(stmt)
        if user is None:
            raise NotFoundError("用户不存在", user_id=user_id)
        return user

    async def bump_session_epoch(self, session: AsyncSession, user: User) -> None:
        """递增 REST 会话世代，使已签发的会话 cookie 全部失效。只 flush。"""
        user.session_epoch = int(user.session_epoch) + 1
        await session.flush()

    async def authenticate_dav(
        self, session: AsyncSession, *, username: str, password: str
    ) -> tuple[User, DavCredential] | None:
        """用 DAV 应用密码校验用户。

        按用户名大小写不敏感加载用户；不存在、已停用或已软删除时返回 None，
        不区分失败原因。只核验 ``revoked_at IS NULL`` 的凭据，密码校验在
        ``asyncio.to_thread`` 中执行。不更新 ``last_used_at``，不提交事务。
        """
        try:
            user = await self.get_by_username_ci(session, username)
        except NotFoundError:
            return None
        stmt = (
            select(DavCredential)
            .where(
                DavCredential.user_id == user.id,
                DavCredential.revoked_at.is_(None),
            )
            .order_by(DavCredential.id)
        )
        credentials = (await session.scalars(stmt)).all()
        for credential in credentials:
            if await asyncio.to_thread(verify_password, password, credential.password_hash):
                return user, credential
        return None

    async def touch_dav_credential(
        self,
        session: AsyncSession,
        credential: DavCredential,
        *,
        user_agent: str | None,
        clock: Clock | None = None,
    ) -> None:
        """更新凭据最近使用时间与 User-Agent。

        ``last_used_at`` 取自 ``clock``（默认 ``get_clock()``），``last_user_agent``
        截断到 512 字符。只 flush，不提交事务。
        """
        now = (clock or get_clock()).now()
        credential.last_used_at = now
        if user_agent is None:
            credential.last_user_agent = None
        else:
            credential.last_user_agent = user_agent[:_USER_AGENT_MAX_LEN]
        await session.flush()
