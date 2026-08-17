"""命令行入口。

meridian serve
meridian migrate
meridian reindex
meridian create-user
meridian create-dav-password
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from collections.abc import Awaitable, Callable, Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from meridian import __version__
from meridian.core.config import Settings

Handler = Callable[[AsyncSession, Settings], Awaitable[int]]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meridian", description="Meridian PIM Server")
    parser.add_argument("--version", action="version", version=f"meridian {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="启动 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")

    sub.add_parser("migrate", help="应用数据库迁移到最新版本")

    reindex = sub.add_parser("reindex", help="从 raw_data 重建投影表")
    reindex.add_argument("--collection", help="只重建指定集合（slug）")
    reindex.add_argument(
        "--important-dates",
        action="store_true",
        help="同时重算 Important Dates 派生日历",
    )

    create_user = sub.add_parser("create-user", help="创建用户")
    create_user.add_argument("--username", required=True)
    create_user.add_argument("--display-name")
    create_user.add_argument("--email")
    create_user.add_argument("--tzid", help="默认时区，缺省取 DEFAULT_TZID")
    create_user.add_argument("--admin", action="store_true")
    create_user.add_argument("--password", help="非交互场景下传入；缺省则提示输入")

    dav_password = sub.add_parser("create-dav-password", help="为用户签发 DAV 应用密码")
    dav_password.add_argument("--username", required=True)
    dav_password.add_argument("--label", required=True, help='用途标签，如 "iPhone"')

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "meridian.main:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0

    if args.command == "migrate":
        from meridian.db.migrate import upgrade_head

        upgrade_head()
        return 0

    if args.command == "reindex":
        return asyncio.run(_reindex(args.collection))

    if args.command == "create-user":
        password = args.password or getpass.getpass("Password: ")
        return asyncio.run(
            _create_user(
                username=args.username,
                password=password,
                display_name=args.display_name,
                email=args.email,
                tzid=args.tzid,
                is_admin=args.admin,
            )
        )

    if args.command == "create-dav-password":
        return asyncio.run(_create_dav_password(args.username, args.label))

    sys.stderr.write(f"未知命令 {args.command!r}\n")
    return 1


async def _session_run(handler: Handler) -> int:
    from meridian.core.config import get_settings
    from meridian.db.session import create_engine, create_session_factory, session_scope

    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            return await handler(session, settings)
    finally:
        await engine.dispose()


async def _reindex(slug: str | None) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        from sqlalchemy import select

        from meridian.db.models.collection import DavCollection
        from meridian.domain.resources.service import ResourceService

        collection_id = None
        if slug:
            collection_id = await session.scalar(
                select(DavCollection.id).where(
                    DavCollection.slug == slug, DavCollection.deleted_at.is_(None)
                )
            )
            if collection_id is None:
                sys.stderr.write(f"集合不存在: {slug}\n")
                return 1
        service = ResourceService(settings)
        count = await service.reindex(session, collection_id=collection_id)
        sys.stdout.write(f"reindex {count} resources\n")
        return 0

    return int(await _session_run(_run))


async def _create_user(
    *,
    username: str,
    password: str,
    display_name: str | None,
    email: str | None,
    tzid: str | None,
    is_admin: bool,
) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        from meridian.domain.users.service import UserService

        user = await UserService().create_user(
            session,
            username=username,
            password=password,
            display_name=display_name,
            email=email,
            tzid=tzid or settings.default_tzid,
            is_admin=is_admin,
        )
        sys.stdout.write(f"created user {user.username} id={user.id}\n")
        return 0

    return int(await _session_run(_run))


async def _create_dav_password(username: str, label: str) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.users.service import UserService

        created = await UserService().create_dav_password(session, username=username, label=label)
        sys.stdout.write(f"DAV password for {username} ({created.label}): {created.password}\n")
        return 0

    return int(await _session_run(_run))


if __name__ == "__main__":
    raise SystemExit(main())
