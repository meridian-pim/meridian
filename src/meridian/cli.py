"""命令行入口。

meridian serve
meridian migrate
meridian reindex
meridian create-user
meridian create-dav-password
meridian update-dav-password
meridian mcp-token issue
meridian mcp-token list
meridian mcp-token set
meridian mcp-token revoke
meridian widget-token issue
meridian widget-token list
meridian widget-token revoke
meridian config
meridian jobs
meridian status
meridian restart
meridian external rekey
"""

from __future__ import annotations  # noqa: I001 - 遵循仓库 AGENTS 的 from 导入顺序

from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
import argparse
import asyncio
import getpass
import json
import sys

from sqlalchemy.ext.asyncio import AsyncSession

from meridian import __version__
from meridian.core.config import Settings

if TYPE_CHECKING:
    from fastapi import FastAPI

    from meridian.db.models.jobs import JobQueueItem, JobRun
    from meridian.domain.app_settings.service import SettingEntry

Handler = Callable[[AsyncSession, Settings], Awaitable[int]]


def _parse_payload_arg(raw: str) -> dict[str, object]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"不是合法 JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("payload 必须是 JSON 对象")
    return {str(key): value for key, value in parsed.items()}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="meridian",
        description="Meridian PIM Server",
        epilog="运行时配置见 docs/09-settings.md",
    )
    parser.add_argument("--version", action="version", version=f"meridian {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="启动 HTTP 服务")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    serve.add_argument("--forwarded-allow-ips")
    serve.add_argument("--crash-dir", type=Path, default=Path(".meridian-crashes"))

    sub.add_parser("migrate", help="应用数据库迁移到最新版本")

    reindex = sub.add_parser("reindex", help="从 raw_data 重建投影表")
    reindex.add_argument("--collection", help="只重建指定集合（slug）")
    reindex.add_argument(
        "--highlights",
        action="store_true",
        help="同时重算 Highlights 派生日历",
    )
    reindex.add_argument(
        "--important-dates",
        dest="highlights",
        action="store_true",
        help="--highlights 的旧名",
    )

    create_user = sub.add_parser("create-user", help="创建用户")
    create_user.add_argument("--username", required=True)
    create_user.add_argument("--display-name")
    create_user.add_argument("--email")
    create_user.add_argument("--tzid", help="默认时区，缺省取注册表 users.default_tzid")
    create_user.add_argument("--admin", action="store_true")
    create_user.add_argument("--password", help="非交互场景下传入；缺省则提示输入")

    dav_password = sub.add_parser("create-dav-password", help="为用户签发 DAV 应用密码")
    dav_password.add_argument("--username", required=True)
    dav_password.add_argument("--label", required=True, help='用途标签，如 "iPhone"')
    dav_password.add_argument(
        "--show-original",
        action="store_true",
        help="DAV 客户端显示覆盖前的只读原文（默认覆盖后）",
    )

    update_dav = sub.add_parser("update-dav-password", help="更新 DAV 应用密码的覆盖层视图")
    update_dav.add_argument("--username", required=True)
    update_dav.add_argument("--id", type=int, required=True, dest="credential_id", metavar="ID")
    update_dav.add_argument(
        "--show-original",
        action=argparse.BooleanOptionalAction,
        required=True,
        help="是否显示覆盖前原文",
    )

    mcp_token = sub.add_parser("mcp-token", help="签发 / 列出 / 吊销 MCP Bearer token")
    mcp_token_sub = mcp_token.add_subparsers(dest="mcp_token_command", required=True)
    mcp_issue = mcp_token_sub.add_parser("issue", help="签发 MCP token（明文只显示一次）")
    mcp_issue.add_argument("--username", required=True)
    mcp_issue.add_argument("--label", required=True, help='用途标签，如 "Hermes"')
    mcp_issue.add_argument(
        "--show-original",
        action="store_true",
        help="主工具显示覆盖前原文（默认覆盖后）",
    )
    mcp_list = mcp_token_sub.add_parser("list", help="列出该用户的 MCP token（含已吊销）")
    mcp_list.add_argument("--username", required=True)
    mcp_set = mcp_token_sub.add_parser("set", help="更新 MCP token 的覆盖层视图开关")
    mcp_set.add_argument("--username", required=True)
    mcp_set.add_argument("--id", type=int, required=True, dest="token_id", metavar="ID")
    mcp_set.add_argument(
        "--show-original",
        action=argparse.BooleanOptionalAction,
        required=True,
        help="是否显示覆盖前原文",
    )
    mcp_revoke = mcp_token_sub.add_parser("revoke", help="吊销指定 MCP token")
    mcp_revoke.add_argument("--username", required=True)
    mcp_revoke.add_argument("--id", type=int, required=True, dest="token_id", metavar="ID")

    widget_token = sub.add_parser("widget-token", help="签发 / 列出 / 吊销 widget Bearer token")
    widget_token_sub = widget_token.add_subparsers(dest="widget_token_command", required=True)
    widget_issue = widget_token_sub.add_parser("issue", help="签发 widget token（明文只显示一次）")
    widget_issue.add_argument("--username", required=True)
    widget_issue.add_argument("--label", required=True, help='用途标签，如 "kiosk"')
    widget_issue.add_argument(
        "--cidrs",
        default="",
        help="允许的来源 CIDR，逗号分隔；空则不限制",
    )
    widget_list = widget_token_sub.add_parser("list", help="列出该用户的 widget token（含已吊销）")
    widget_list.add_argument("--username", required=True)
    widget_revoke = widget_token_sub.add_parser("revoke", help="吊销指定 widget token")
    widget_revoke.add_argument("--username", required=True)
    widget_revoke.add_argument("--id", type=int, required=True, dest="token_id", metavar="ID")

    config = sub.add_parser(
        "config",
        help="查看或修改运行时配置（见 docs/09-settings.md）",
        description="查看或修改运行时配置。完整清单见 docs/09-settings.md。",
    )
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("list", help="列出全部配置项")
    g = config_sub.add_parser("get", help="读取一个配置项")
    g.add_argument("key")
    s = config_sub.add_parser("set", help="写入一个配置项")
    s.add_argument("key")
    s.add_argument("value")
    s.add_argument("--apply", action="store_true", help="立即执行 on_change 动作")
    u = config_sub.add_parser("unset", help="删除覆盖，恢复默认")
    u.add_argument("key")
    u.add_argument("--apply", action="store_true", help="立即执行 on_change 动作")

    jobs = sub.add_parser(
        "jobs",
        help="查看与操作任务队列",
        description=(
            "任务队列。同步重建投影仍用 `meridian reindex`；"
            "平台任务用 `meridian jobs run system.reindex`。"
        ),
    )
    jobs_sub = jobs.add_subparsers(dest="jobs_command", required=True)

    jobs_list = jobs_sub.add_parser("list", help="列出队列项")
    jobs_list.add_argument(
        "--state", help="按状态过滤：pending/waiting/running/done/failed/cancelled"
    )
    jobs_list.add_argument("--job", dest="job_name", help="按任务名过滤")
    jobs_list.add_argument("--all", action="store_true", help="包含 hidden 任务的队列项")

    jobs_runs = jobs_sub.add_parser("runs", help="列出运行历史")
    jobs_runs.add_argument("--job", dest="job_name", help="按任务名过滤")
    jobs_runs.add_argument("--limit", type=int, default=100, metavar="N")

    jobs_show = jobs_sub.add_parser("show", help="查看一条 run 或队列项")
    jobs_show.add_argument("id", type=int, metavar="ID")

    jobs_run = jobs_sub.add_parser(
        "run",
        help="手动入队一个任务",
        description=(
            "手动入队一个任务。--payload 须为 JSON 对象。"
            "system.reindex：collection_id（int）指定单个集合；"
            "slug 重建该 slug 下所有用户的活集合；"
            "slug + user_id 限定该用户；都不给则全部活资源；单独 user_id 非法。"
        ),
    )
    jobs_run.add_argument("name")
    jobs_run.add_argument(
        "--payload",
        type=_parse_payload_arg,
        help=(
            "JSON 对象。system.reindex：collection_id（int）指定单个集合；"
            "slug 重建该 slug 下所有用户的活集合；slug + user_id 限定该用户；"
            "都不给则全部活资源；单独 user_id 非法"
        ),
    )
    jobs_run.add_argument("--dedupe-key", dest="dedupe_key", metavar="KEY")

    jobs_cancel = jobs_sub.add_parser("cancel", help="取消队列项")
    jobs_cancel.add_argument("id", type=int, metavar="ID")

    jobs_retry = jobs_sub.add_parser("retry", help="重试终态队列项")
    jobs_retry.add_argument("id", type=int, metavar="ID")

    sub.add_parser("status", help="进程、探针与队列深度")
    sub.add_parser("restart", help="入队 system.restart，由服务端按策略退出")

    external = sub.add_parser("external", help="外部 CalDAV 源运维")
    external_sub = external.add_subparsers(dest="external_command", required=True)
    rekey = external_sub.add_parser("rekey", help="用当前 APP_SECRET 重新加密所有外部源凭证")
    rekey.add_argument("--old-secret", required=True, help="轮换前的 APP_SECRET")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "serve":
        import uvicorn

        if args.reload:
            # 开发重载器会生成额外的监控进程，不参与生产进程的退出判断。
            uvicorn.run(
                "meridian.main:create_app",
                factory=True,
                host=args.host,
                port=args.port,
                reload=True,
                forwarded_allow_ips=args.forwarded_allow_ips,
            )
            return 0

        from meridian.domain.error_log.crashes import CrashJournal

        with CrashJournal(args.crash_dir).monitor() as journal:
            # 保持工厂在 Uvicorn 信号处理范围内执行，启动期间的 SIGTERM 也可优雅退出。
            def server_app() -> FastAPI:
                from meridian.main import create_app

                app = create_app()
                app.state.crash_journal = journal
                return app

            config = uvicorn.Config(
                server_app,
                factory=True,
                host=args.host,
                port=args.port,
                workers=1,
                forwarded_allow_ips=args.forwarded_allow_ips,
                callback_notify=journal.confirm_running,
                timeout_notify=60,
            )
            try:
                uvicorn.Server(config).run()
            except KeyboardInterrupt:
                return 0
        return 0

    if args.command == "migrate":
        from meridian.db.migrate import upgrade_head

        upgrade_head()
        return 0

    if args.command == "reindex":
        return asyncio.run(_reindex(args.collection, highlights=args.highlights))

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
        return asyncio.run(_create_dav_password(args.username, args.label, args.show_original))

    if args.command == "update-dav-password":
        return asyncio.run(
            _update_dav_password(args.username, args.credential_id, args.show_original)
        )

    if args.command == "mcp-token":
        return asyncio.run(_mcp_token_dispatch(args))

    if args.command == "widget-token":
        return asyncio.run(_widget_token_dispatch(args))

    if args.command == "config":
        return asyncio.run(_config_dispatch(args))

    if args.command == "jobs":
        return asyncio.run(_jobs_dispatch(args))

    if args.command == "status":
        return asyncio.run(_status())

    if args.command == "restart":
        return asyncio.run(_restart())

    if args.command == "external":
        return asyncio.run(_external_dispatch(args))

    sys.stderr.write(f"未知命令 {args.command!r}\n")
    return 1


async def _session_run(handler: Handler) -> int:
    from meridian.core.config import get_settings
    from meridian.core.errors import MeridianError
    from meridian.db.session import create_engine, create_session_factory, session_scope

    settings = get_settings()
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        async with session_scope(factory) as session:
            return await handler(session, settings)
    except MeridianError as exc:
        sys.stderr.write(f"{exc.message}\n")
        return 1
    finally:
        await engine.dispose()


def _ensure_job_tasks() -> None:
    """import 即登记描述符与 handler。"""
    import meridian.jobs.tasks  # noqa: F401


def _is_likely_supervised() -> bool:
    try:
        from meridian.jobs.restart import is_likely_supervised
    except ImportError:
        return False
    return bool(is_likely_supervised())


def _cli_ts(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.isoformat()


def _cli_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _cli_optional(value: object | None) -> str:
    if value is None:
        return ""
    return str(value)


def _format_cli_value(value: object) -> str:
    """stdout 用的规范值：bool/int/str 走 str()，字符串不加 JSON 引号。"""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _write_setting_block(entry: SettingEntry) -> None:
    overridden = "yes" if entry.overridden else "no"
    restart = "yes" if entry.restart_required else "no"
    sys.stdout.write(f"{entry.key}\n")
    sys.stdout.write(
        f"  type={entry.type}  value={_format_cli_value(entry.value)}  "
        f"default={_format_cli_value(entry.default)}  overridden={overridden}  "
        f"on_change={entry.on_change}  restart_required={restart}\n"
    )


def _write_queue_list_line(item: JobQueueItem) -> None:
    dedupe = "" if item.dedupe_key is None else item.dedupe_key
    waiting_reason = "" if item.waiting_reason is None else item.waiting_reason
    sys.stdout.write(
        f"queue_id={item.id}  job={item.job_name}  state={item.state}  "
        f"attempts={item.attempts}/{item.max_attempts}  "
        f"run_after={_cli_ts(item.run_after)}  dedupe_key={dedupe}  "
        f"waiting_reason={waiting_reason}\n"
    )


def _write_run_list_line(run: JobRun) -> None:
    sys.stdout.write(
        f"run_id={run.id}  queue_id={_cli_optional(run.queue_id)}  job={run.job_name}  "
        f"status={run.status}  attempt={run.attempt}  started={_cli_ts(run.started_at)}  "
        f"duration_ms={_cli_optional(run.duration_ms)}\n"
    )


def _write_queue_show(item: JobQueueItem) -> None:
    sys.stdout.write("kind=queue\n")
    sys.stdout.write(f"queue_id={item.id}\n")
    sys.stdout.write(f"job={item.job_name}\n")
    sys.stdout.write(f"state={item.state}\n")
    sys.stdout.write(f"attempts={item.attempts}\n")
    sys.stdout.write(f"max_attempts={item.max_attempts}\n")
    sys.stdout.write(f"priority={item.priority}\n")
    sys.stdout.write(f"run_after={_cli_ts(item.run_after)}\n")
    sys.stdout.write(f"dedupe_key={_cli_optional(item.dedupe_key)}\n")
    sys.stdout.write(f"after_queue_id={_cli_optional(item.after_queue_id)}\n")
    sys.stdout.write(f"waiting_reason={_cli_optional(item.waiting_reason)}\n")
    sys.stdout.write(f"enqueued_by={_cli_optional(item.enqueued_by)}\n")
    sys.stdout.write(f"locked_by={_cli_optional(item.locked_by)}\n")
    sys.stdout.write(f"locked_at={_cli_ts(item.locked_at)}\n")
    sys.stdout.write(f"cancel_requested_at={_cli_ts(item.cancel_requested_at)}\n")
    sys.stdout.write(f"last_error={_cli_json(item.last_error)}\n")
    sys.stdout.write(f"created_at={_cli_ts(item.created_at)}\n")
    sys.stdout.write(f"updated_at={_cli_ts(item.updated_at)}\n")
    sys.stdout.write(f"payload={_cli_json(item.payload)}\n")


def _write_run_show(run: JobRun) -> None:
    sys.stdout.write("kind=run\n")
    sys.stdout.write(f"run_id={run.id}\n")
    sys.stdout.write(f"queue_id={_cli_optional(run.queue_id)}\n")
    sys.stdout.write(f"job={run.job_name}\n")
    sys.stdout.write(f"status={run.status}\n")
    sys.stdout.write(f"trigger={run.trigger}\n")
    sys.stdout.write(f"attempt={run.attempt}\n")
    sys.stdout.write(f"started={_cli_ts(run.started_at)}\n")
    sys.stdout.write(f"finished={_cli_ts(run.finished_at)}\n")
    sys.stdout.write(f"duration_ms={_cli_optional(run.duration_ms)}\n")
    sys.stdout.write(f"heartbeat_at={_cli_ts(run.heartbeat_at)}\n")
    sys.stdout.write(f"worker_id={_cli_optional(run.worker_id)}\n")
    sys.stdout.write(f"actor_id={_cli_optional(run.actor_id)}\n")
    sys.stdout.write(f"progress={_cli_json(run.progress)}\n")
    sys.stdout.write(f"checkpoint={_cli_json(run.checkpoint)}\n")
    sys.stdout.write(f"stats={_cli_json(run.stats)}\n")
    sys.stdout.write(f"error={_cli_json(run.error)}\n")


def _format_pending_restart(raw: object) -> str:
    if isinstance(raw, list):
        return ",".join(str(item) for item in raw)
    if raw is None:
        return ""
    return str(raw)


async def _fetch_ready(base_url: str) -> dict[str, object] | None:
    """GET {base_url}/ready；连不上或非 200 返回 None，不抛。"""
    import httpx

    from meridian.core.urls import join_public_url

    url = join_public_url(base_url, "/ready")
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(url)
    except httpx.RequestError as exc:
        sys.stderr.write(f"server=unreachable: {exc}\n")
        return None
    if response.status_code != 200:
        sys.stderr.write(f"GET {url} -> HTTP {response.status_code}\n")
        return None
    try:
        body = response.json()
    except ValueError:
        sys.stderr.write(f"GET {url} 返回非 JSON\n")
        return None
    if not isinstance(body, dict):
        sys.stderr.write(f"GET {url} JSON 不是对象\n")
        return None
    return body


async def _queue_depth(session: AsyncSession) -> tuple[int, int, int]:
    from sqlalchemy import func, select

    from meridian.db.models.jobs import JobQueueItem
    from meridian.db.types import JobState

    pending = await session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.state == JobState.PENDING)
    )
    waiting = await session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.state == JobState.WAITING)
    )
    running = await session.scalar(
        select(func.count()).select_from(JobQueueItem).where(JobQueueItem.state == JobState.RUNNING)
    )
    return int(pending or 0), int(waiting or 0), int(running or 0)


async def _reindex(slug: str | None, *, highlights: bool = False) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from sqlalchemy import select

        from meridian.db.models.collection import DavCollection
        from meridian.domain.app_settings.service import AppSettingsService
        from meridian.domain.resources.service import ResourceService

        collection_ids: list[int] | None = None
        if slug:
            found = [
                int(item)
                for item in (
                    await session.scalars(
                        select(DavCollection.id)
                        .where(
                            DavCollection.slug == slug,
                            DavCollection.deleted_at.is_(None),
                        )
                        .order_by(DavCollection.id)
                    )
                ).all()
            ]
            if not found:
                sys.stderr.write(f"集合不存在: {slug}\n")
                return 1
            collection_ids = found
        runtime = await AppSettingsService().get_snapshot(session)
        service = ResourceService(runtime)
        if collection_ids is None:
            count = await service.reindex(session, collection_id=None)
        else:
            count = 0
            for collection_id in collection_ids:
                count += await service.reindex(session, collection_id=collection_id)
        sys.stdout.write(f"reindex {count} resources\n")
        if highlights:
            from meridian.domain.highlights.service import HighlightsService

            await HighlightsService(runtime).reconcile_all(session)
            sys.stdout.write("highlights reconciled\n")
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
        del settings
        from meridian.domain.app_settings.service import AppSettingsService
        from meridian.domain.users.service import UserService

        runtime = await AppSettingsService().get_snapshot(session)
        user = await UserService().create_user(
            session,
            username=username,
            password=password,
            display_name=display_name,
            email=email,
            tzid=tzid or runtime.users.default_tzid,
            runtime=runtime,
            is_admin=is_admin,
        )
        sys.stdout.write(f"created user {user.username} id={user.id}\n")
        return 0

    return int(await _session_run(_run))


async def _create_dav_password(username: str, label: str, show_original: bool) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.users.service import UserService

        created = await UserService().create_dav_password(
            session, username=username, label=label, show_original=show_original
        )
        sys.stdout.write(f"DAV password for {username} ({created.label}): {created.password}\n")
        return 0

    return int(await _session_run(_run))


async def _update_dav_password(username: str, credential_id: int, show_original: bool) -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.users.service import UserService

        users = UserService()
        user = await users.get_by_username(session, username)
        await users.update_dav_show_original(
            session, credential_id, show_original=show_original, user_id=user.id
        )
        sys.stdout.write(
            f"updated id={credential_id} user={username} show_original={show_original}\n"
        )
        return 0

    return int(await _session_run(_run))


async def _mcp_token_dispatch(args: argparse.Namespace) -> int:
    command = args.mcp_token_command

    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.mcp_tokens.service import McpTokenService
        from meridian.domain.users.service import UserService

        service = McpTokenService()
        if command == "issue":
            issued = await service.issue(
                session,
                username=args.username,
                label=args.label,
                show_original=bool(args.show_original),
            )
            sys.stdout.write(f"MCP token for {args.username} ({issued.label}): {issued.token}\n")
            sys.stdout.write("This token will not be shown again.\n")
            return 0
        if command == "list":
            tokens = await service.list_for_user(session, username=args.username)
            for item in tokens:
                revoked = "yes" if item.revoked_at is not None else "no"
                sys.stdout.write(
                    f"id={item.token_id}  label={item.label}  "
                    f"created_at={_cli_ts(item.created_at)}  "
                    f"last_used_at={_cli_ts(item.last_used_at)}  "
                    f"show_original={item.show_original}  "
                    f"revoked={revoked}\n"
                )
            return 0
        if command == "set":
            user = await UserService().get_by_username(session, args.username)
            await service.update_show_original(
                session,
                args.token_id,
                show_original=args.show_original,
                user_id=user.id,
            )
            sys.stdout.write(
                f"updated id={args.token_id} user={args.username} "
                f"show_original={args.show_original}\n"
            )
            return 0
        if command == "revoke":
            await service.revoke(session, username=args.username, token_id=args.token_id)
            sys.stdout.write(f"revoked id={args.token_id} user={args.username}\n")
            return 0
        sys.stderr.write(f"未知 mcp-token 子命令 {command!r}\n")
        return 1

    return int(await _session_run(_run))


async def _widget_token_dispatch(args: argparse.Namespace) -> int:
    command = args.widget_token_command

    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.widget_tokens.service import WidgetTokenService

        service = WidgetTokenService()
        if command == "issue":
            issued = await service.issue(
                session,
                username=args.username,
                label=args.label,
                allowed_cidrs=args.cidrs,
            )
            sys.stdout.write(f"Widget token for {args.username} ({issued.label}): {issued.token}\n")
            sys.stdout.write("This token will not be shown again.\n")
            return 0
        if command == "list":
            tokens = await service.list_for_user(session, username=args.username)
            for item in tokens:
                revoked = "yes" if item.revoked_at is not None else "no"
                cidrs = item.allowed_cidrs or "*"
                sys.stdout.write(
                    f"id={item.token_id}  label={item.label}  "
                    f"cidrs={cidrs}  "
                    f"created_at={_cli_ts(item.created_at)}  "
                    f"last_used_at={_cli_ts(item.last_used_at)}  "
                    f"revoked={revoked}\n"
                )
            return 0
        if command == "revoke":
            await service.revoke(session, username=args.username, token_id=args.token_id)
            sys.stdout.write(f"revoked id={args.token_id} user={args.username}\n")
            return 0
        sys.stderr.write(f"未知 widget-token 子命令 {command!r}\n")
        return 1

    return int(await _session_run(_run))


async def _config_dispatch(args: argparse.Namespace) -> int:
    command = args.config_command

    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        from meridian.domain.app_settings.service import AppSettingsService

        service = AppSettingsService()
        if command == "list":
            for entry in await service.list_current(session):
                _write_setting_block(entry)
            return 0
        if command == "get":
            entry = await service.get(session, args.key)
            sys.stdout.write(f"{_format_cli_value(entry.value)}\n")
            return 0
        if command == "set":
            await service.set(
                session,
                args.key,
                args.value,
                actor_id=None,
                apply=args.apply,
                source="cli",
            )
            entry = await service.get(session, args.key)
            sys.stdout.write(f"set {entry.key}={_format_cli_value(entry.value)}\n")
            if args.apply:
                sys.stdout.write(f"applied on_change={entry.on_change}\n")
            return 0
        if command == "unset":
            await service.unset(
                session,
                args.key,
                actor_id=None,
                apply=args.apply,
                source="cli",
            )
            entry = await service.get(session, args.key)
            restored = _format_cli_value(entry.default)
            sys.stdout.write(f"unset {entry.key} (restored default {restored})\n")
            if args.apply:
                sys.stdout.write(f"applied on_change={entry.on_change}\n")
            return 0
        sys.stderr.write(f"未知 config 子命令 {command!r}\n")
        return 1

    return int(await _session_run(_run))


async def _jobs_dispatch(args: argparse.Namespace) -> int:
    command = args.jobs_command

    async def _run(session: AsyncSession, settings: Settings) -> int:
        del settings
        _ensure_job_tasks()
        from meridian.core.errors import NotFoundError, UnknownJobError
        from meridian.core.job_registry import JOBS
        from meridian.db.types import JobTrigger
        from meridian.domain.jobs.service import JobService

        service = JobService()
        if command == "list":
            items = await service.list_queue(
                session,
                job_name=args.job_name,
                state=args.state,
                limit=1000,
            )
            for item in items:
                if not args.all:
                    try:
                        if JOBS.get(item.job_name).hidden:
                            continue
                    except UnknownJobError:
                        pass
                _write_queue_list_line(item)
            return 0
        if command == "runs":
            limit = args.limit if args.limit > 0 else 100
            runs = await service.list_runs(session, job_name=args.job_name, limit=limit)
            for run in runs:
                _write_run_list_line(run)
            return 0
        if command == "show":
            try:
                run = await service.get_run(session, args.id)
            except NotFoundError:
                item = await service.get_queue_item(session, args.id)
                _write_queue_show(item)
                return 0
            _write_run_show(run)
            return 0
        if command == "run":
            name = args.name
            dedupe_key = args.dedupe_key or f"manual:{name}"
            item = await service.enqueue(
                session,
                name,
                payload=args.payload,
                trigger=JobTrigger.MANUAL,
                dedupe_key=dedupe_key,
                enqueued_by="cli",
            )
            sys.stdout.write(
                f"enqueued queue_id={item.id} job={item.job_name} state={item.state}\n"
            )
            return 0
        if command == "cancel":
            item = await service.request_cancel(session, args.id)
            sys.stdout.write(
                f"cancelled queue_id={item.id} job={item.job_name} state={item.state}\n"
            )
            return 0
        if command == "retry":
            item = await service.retry(session, args.id)
            sys.stdout.write(f"retried queue_id={item.id} job={item.job_name} state={item.state}\n")
            return 0
        sys.stderr.write(f"未知 jobs 子命令 {command!r}\n")
        return 1

    return int(await _session_run(_run))


async def _status() -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        _ensure_job_tasks()
        from sqlalchemy import select, text

        from meridian.core.urls import join_public_url
        from meridian.db.models.jobs import JobRun
        from meridian.db.types import JobRunStatus
        from meridian.domain.app_settings.service import AppSettingsService

        try:
            await session.execute(text("SELECT 1"))
        except Exception as exc:
            sys.stderr.write(f"{exc}\n")
            return 1

        snapshot = await AppSettingsService().get_snapshot(session)
        base_url = join_public_url(snapshot.server.base_url)
        database = "ok"
        pending_restart = ""
        ready = await _fetch_ready(snapshot.server.base_url)
        server_line: str | None = None
        if ready is None:
            pending_restart = "unknown"
            server_line = "unreachable"
        else:
            raw_db = ready.get("database")
            if isinstance(raw_db, str) and raw_db:
                database = raw_db
            pending_restart = _format_pending_restart(ready.get("pending_restart"))

        pending, waiting, running = await _queue_depth(session)
        supervised = "yes" if _is_likely_supervised() else "no"

        sys.stdout.write("name=meridian\n")
        sys.stdout.write(f"version={__version__}\n")
        sys.stdout.write(f"base_url={base_url}\n")
        sys.stdout.write(f"database={database}\n")
        sys.stdout.write(f"pending_restart={pending_restart}\n")
        if server_line is not None:
            sys.stdout.write(f"server={server_line}\n")
        sys.stdout.write(f"restart_strategy={settings.restart_strategy}\n")
        sys.stdout.write(f"supervised={supervised}\n")
        sys.stdout.write(f"scheduler_enabled={settings.scheduler_enabled}\n")
        sys.stdout.write(f"queue_pending={pending}\n")
        sys.stdout.write(f"queue_waiting={waiting}\n")
        sys.stdout.write(f"queue_running={running}\n")
        running_runs = (
            await session.scalars(
                select(JobRun)
                .where(JobRun.status == JobRunStatus.RUNNING)
                .order_by(JobRun.started_at.desc(), JobRun.id.desc())
            )
        ).all()
        for run in running_runs:
            sys.stdout.write(f"running job={run.job_name} run_id={run.id}\n")
        return 0

    return int(await _session_run(_run))


async def _external_dispatch(args: argparse.Namespace) -> int:
    command = args.external_command

    async def _run(session: AsyncSession, settings: Settings) -> int:
        if command == "rekey":
            return await _external_rekey(session, settings, old_secret=args.old_secret)
        sys.stderr.write(f"未知 external 子命令 {command!r}\n")
        return 1

    return int(await _session_run(_run))


async def _external_rekey(session: AsyncSession, settings: Settings, *, old_secret: str) -> int:
    from sqlalchemy import or_, select

    from meridian.core.errors import InvalidPayloadError
    from meridian.core.logging import get_logger
    from meridian.db.models.app_settings import AppSetting
    from meridian.db.models.external import ExternalSource
    from meridian.db.models.user_plugin_setting import UserPluginSetting
    from meridian.domain.app_settings.redact import is_secret_setting_key
    from meridian.plugins.errors import PluginStartupError
    from meridian.plugins.loader import get_loaded_plugins, load_plugins, plugins_are_loaded
    from meridian.sync.credentials import (
        PLUGIN_ENCRYPT_PREFIX,
        reencrypt_plugin_setting,
        reencrypt_secret,
    )

    log = get_logger(__name__)
    sources = (
        await session.scalars(
            select(ExternalSource).where(
                or_(
                    ExternalSource.encrypted_credentials.is_not(None),
                    ExternalSource.encrypted_url.is_not(None),
                )
            )
        )
    ).all()

    # Explicit descriptors cover plugin-defined secrets whose key does not itself
    # contain a credential-like word. Prefix-marked values are always ciphertext
    # and can be rekeyed even if the plugin is currently unavailable.
    if not plugins_are_loaded():
        # CLI runs do not assemble the FastAPI app, so load descriptors explicitly.
        # A plugin load failure aborts before any ORM row is modified.
        try:
            load_plugins(extra_dir=settings.meridian_plugins_dir)
        except PluginStartupError as exc:
            exc.report(log.error, "meridian.cli.plugins_failed")
            sys.stderr.write(f"{exc.operator_message}\n")
            return 1

    secret_settings: set[tuple[str, str]] = set()
    loaded_plugins = get_loaded_plugins()
    for plugin_id in loaded_plugins.ids():
        loaded = loaded_plugins.get(plugin_id)
        if loaded is None:
            continue
        for descriptor in (*loaded.context.admin_settings, *loaded.context.user_settings):
            if descriptor.secret or is_secret_setting_key(descriptor.key):
                secret_settings.add((plugin_id, descriptor.key))

    admin_rows = list(
        await session.scalars(select(AppSetting).where(AppSetting.key.like("plugin.%")))
    )
    user_rows = list(await session.scalars(select(UserPluginSetting)))

    # Build every replacement before mutating ORM rows. Any undecryptable value
    # stops the command with zero writes, including rows loaded earlier here.
    source_updates: list[tuple[ExternalSource, str, bytes]] = []
    admin_updates: list[tuple[AppSetting, str]] = []
    user_updates: list[tuple[UserPluginSetting, str]] = []
    failed: list[tuple[str, int | str]] = []
    for source in sources:
        try:
            if source.encrypted_credentials is not None:
                source_updates.append(
                    (
                        source,
                        "encrypted_credentials",
                        reencrypt_secret(
                            source.encrypted_credentials,
                            old_secret=old_secret,
                            new_secret=settings.app_secret,
                        ),
                    )
                )
            if source.encrypted_url is not None:
                source_updates.append(
                    (
                        source,
                        "encrypted_url",
                        reencrypt_secret(
                            source.encrypted_url,
                            old_secret=old_secret,
                            new_secret=settings.app_secret,
                        ),
                    )
                )
        except InvalidPayloadError:
            failed.append(("external_source", int(source.id)))

    for admin_row in admin_rows:
        if not isinstance(admin_row.value, str):
            continue
        plugin_id, separator, key = admin_row.key.removeprefix("plugin.").partition(".")
        if not separator:
            continue
        is_marked_ciphertext = admin_row.value.startswith(PLUGIN_ENCRYPT_PREFIX)
        if not is_marked_ciphertext and (plugin_id, key) not in secret_settings:
            continue
        try:
            admin_updates.append(
                (
                    admin_row,
                    reencrypt_plugin_setting(
                        admin_row.value,
                        old_secret=old_secret,
                        new_secret=settings.app_secret,
                    ),
                )
            )
        except InvalidPayloadError:
            failed.append(("plugin_global", admin_row.key))

    for user_row in user_rows:
        if not isinstance(user_row.value, str):
            continue
        is_marked_ciphertext = user_row.value.startswith(PLUGIN_ENCRYPT_PREFIX)
        if not is_marked_ciphertext and (user_row.plugin_id, user_row.key) not in secret_settings:
            continue
        try:
            user_updates.append(
                (
                    user_row,
                    reencrypt_plugin_setting(
                        user_row.value,
                        old_secret=old_secret,
                        new_secret=settings.app_secret,
                    ),
                )
            )
        except InvalidPayloadError:
            failed.append(("plugin_user", int(user_row.id)))

    if failed:
        for kind, identifier in failed:
            log.error("无法预检可逆凭据密文", credential_type=kind, record_id=identifier)
        sys.stdout.write(f"rekeyed=0 failed={len(failed)} plugin_global=0 plugin_user=0\n")
        return 1

    for source, attribute, encrypted_value in source_updates:
        setattr(source, attribute, encrypted_value)
    for admin_row, encrypted_setting in admin_updates:
        admin_row.value = encrypted_setting
    for user_row, encrypted_setting in user_updates:
        user_row.value = encrypted_setting
    await session.flush()

    source_count = len({int(source.id) for source, _, _ in source_updates})
    sys.stdout.write(
        f"rekeyed={source_count} failed=0 plugin_global={len(admin_updates)} "
        f"plugin_user={len(user_updates)}\n"
    )
    return 0


async def _restart() -> int:
    async def _run(session: AsyncSession, settings: Settings) -> int:
        _ensure_job_tasks()
        from meridian.db.types import JobTrigger
        from meridian.domain.jobs.service import JobService

        strategy = settings.restart_strategy
        if strategy == "disabled":
            sys.stderr.write("RESTART_STRATEGY=disabled，请手工重启进程\n")
        elif strategy == "exit" and not _is_likely_supervised():
            sys.stderr.write(
                "RESTART_STRATEGY=exit 且当前不像受托管进程；"
                "入队后服务端将对本进程 SIGTERM，可能无人拉起\n"
            )
        item = await JobService().enqueue(
            session,
            "system.restart",
            trigger=JobTrigger.MANUAL,
            dedupe_key="system.restart",
            max_attempts=1,
            enqueued_by="cli",
        )
        sys.stdout.write(f"restart queued queue_id={item.id} strategy={strategy}\n")
        return 0

    return int(await _session_run(_run))


if __name__ == "__main__":
    raise SystemExit(main())
