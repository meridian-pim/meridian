"""DAV request dependencies: session, auth, tenant check.

L1 adapter: does not import ``meridian.db``. Session factory lives on
``app.state.session_factory`` (wired in ``main.py``).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, Request

from meridian.core.errors import PermissionDeniedError
from meridian.dav.auth import authenticate_request
from meridian.dav.paths import COMPAT_ROOT, DAV_ROOT
from meridian.domain.app_settings.runtime import RuntimeSettings
from meridian.domain.app_settings.service import AppSettingsService
from meridian.domain.resources.service import run_after_commit_hooks

logger = logging.getLogger(__name__)

Session = Any
User = Any


def bind_dav_view(request: Request) -> None:
    """Select Full vs Compat tree from the URL. Does not change storage."""
    path = request.url.path
    if path.startswith(COMPAT_ROOT):
        request.state.dav_root = COMPAT_ROOT
        request.state.dav_compat = True
    else:
        request.state.dav_root = DAV_ROOT
        request.state.dav_compat = False


def dav_root_of(request: Request) -> str:
    return getattr(request.state, "dav_root", DAV_ROOT)


def dav_compat_of(request: Request) -> bool:
    return bool(getattr(request.state, "dav_compat", False))


async def get_session(request: Request) -> AsyncIterator[Session]:
    """One HTTP request = one session = one transaction.

    Commit on success, then run after-commit hooks. Rollback on error.
    """
    factory = request.app.state.session_factory
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        try:
            await run_after_commit_hooks(session)
        except Exception:
            logger.exception("事务已提交，但提交后钩子执行失败")


async def current_runtime(session: Session) -> RuntimeSettings:
    return await AppSettingsService().get_snapshot(session)


async def current_user(
    request: Request,
    session: Annotated[Session, Depends(get_session, scope="function")],
) -> User:
    bind_dav_view(request)
    runtime = await current_runtime(session)
    request.state.runtime = runtime
    user = await authenticate_request(request, session, runtime)
    request.state.dav_user_id = user.id
    return user


def dav_show_original_of(request: Request) -> bool:
    """覆盖后视图为 False（默认）。缺凭据时按覆盖后处理。"""
    return bool(getattr(request.state, "dav_show_original", False))


def dav_credential_id_of(request: Request) -> int | None:
    raw = getattr(request.state, "dav_credential_id", None)
    return int(raw) if raw is not None else None


def assert_same_user(path_user: str, user: User) -> None:
    """Path ``{user}`` must equal the authenticated principal (case-insensitive)."""
    if path_user.lower() != str(user.username).lower():
        raise PermissionDeniedError("禁止访问其他用户的 DAV 资源")


DavSession = Annotated[Session, Depends(get_session, scope="function")]
DavUser = Annotated[User, Depends(current_user)]
