"""用户与 DAV 应用密码。CLI / seed 走这里，不直接写 SQL。"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.errors import ConflictError, NotFoundError
from meridian.core.passwords import hash_password
from meridian.db.models.user import DavCredential, User
from meridian.domain.collections.service import CollectionService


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
        display_name: str | None = None,
        email: str | None = None,
        tzid: str = "UTC",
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
        await self._collections.ensure_defaults(session, user.id)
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
