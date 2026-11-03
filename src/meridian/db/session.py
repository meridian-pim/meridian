"""异步引擎与会话。

Service 接收 session，不自己创建，也不 commit。
事务提交由最外层（CLI / HTTP 依赖 / 测试 fixture）完成。
session_scope 在 commit 成功后执行 session.info["meridian_after_commit"] 中的 hook。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.engine import URL
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from meridian.core.config import Settings

AFTER_COMMIT_KEY = "meridian_after_commit"


def create_engine(
    settings: Settings,
    *,
    pool_size: int | None = None,
    max_overflow: int | None = None,
    echo: bool | None = None,
) -> AsyncEngine:
    """创建应用引擎。未传池参数时用描述符默认值 5 / 5 / False（CLI、尚无快照的测试）。"""
    return create_async_engine(
        settings.sqlalchemy_url,
        pool_size=5 if pool_size is None else pool_size,
        max_overflow=5 if max_overflow is None else max_overflow,
        echo=False if echo is None else echo,
        pool_pre_ping=True,
    )


def create_bootstrap_engine(settings: Settings) -> AsyncEngine:
    """启动期短命引擎：只为读 ``app_settings`` 快照，不用连接池。"""
    return create_unpooled_engine(settings.sqlalchemy_url)


def create_unpooled_engine(database_url: str | URL) -> AsyncEngine:
    """创建不使用连接池的引擎，连接在关闭时直接归还数据库。"""
    return create_async_engine(
        database_url,
        poolclass=NullPool,
        pool_pre_ping=True,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def asyncpg_dsn(sqlalchemy_url: str, *, database: str | None = None) -> str:
    """把 SQLAlchemy URL 转成 asyncpg 可连接的 DSN。"""
    url = make_url(sqlalchemy_url)
    if database is not None:
        url = url.set(database=database)
    return url.render_as_string(hide_password=False).replace(
        "postgresql+asyncpg://", "postgresql://"
    )


@asynccontextmanager
async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        hooks = list(session.info.pop(AFTER_COMMIT_KEY, []) or [])
        for hook in hooks:
            await hook()
