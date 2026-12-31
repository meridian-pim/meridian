"""MCP 授权清单。新增工具、数据种类或投影须分配新权限，禁止通配符。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from meridian.core.clock import get_clock
from meridian.core.errors import InvalidPayloadError, NotFoundError
from meridian.db.models.app_settings import AppSetting
from meridian.db.models.mcp_token import McpPolicyVersion, McpToken
from meridian.db.models.user import User
from meridian.domain.mcp_tokens.schemas import VerifiedMcpToken
from meridian.domain.plugin_settings.personal import personal_access
from meridian.domain.plugin_settings.service import PluginSettingsService
from meridian.plugins.loader import get_loaded_plugins
from meridian.plugins.names import mcp_tool_name

# 原版契约固定在此。跨类型工具必须同时拥有各类型读取权限。
LEGACY = frozenset(
    {
        "calendars.read",
        "events.read",
        "events.write",
        "tasks.read",
        "tasks.write",
        "contacts.read",
        "contacts.write",
        "comments.read",
        "comments.write",
    }
)
ALL_READ = frozenset({"events.read", "tasks.read", "contacts.read"})
MANAGEMENT = {
    "my_plugins": "status",
    "my_plugin_toggle": "toggle",
    "my_plugin_settings": "options",
    "my_plugin_update": "configure",
}
SYSTEM: dict[str, frozenset[str]] = {
    "preferences_get": frozenset({"preferences.read"}),
    "preferences_update": frozenset({"preferences.write"}),
    "project_tree": frozenset({"projects.read"}),
    "project_save": frozenset({"projects.write"}),
    "event_projects": frozenset({"projects.read", "events.read"}),
    "todo_tree": frozenset({"projects.read", "tasks.read"}),
    "event_bind_project": frozenset({"projects.write", "events.write"}),
    "todo_bind_project": frozenset({"projects.write", "tasks.write"}),
    "subtask_set": frozenset({"projects.write", "tasks.write"}),
    "subtask_create": frozenset({"projects.write", "tasks.write"}),
    "time_list": frozenset({"time.read"}),
    "time_summary": frozenset({"time.read"}),
    "timer_status": frozenset({"time.read"}),
    "time_add": frozenset({"time.write"}),
    "time_edit": frozenset({"time.write"}),
    "timer_start": frozenset({"time.write"}),
    "timer_action": frozenset({"time.write"}),
    "trash_list": ALL_READ | {"trash.read"},
    "tag_catalog": ALL_READ | {"tags.read"},
    "tag_operation": ALL_READ | {"tags.read"},
    "tag_color": ALL_READ | {"tags.write"},
    "tag_order": ALL_READ | {"tags.write"},
    "tag_rename": frozenset({"tags.write", "events.write", "tasks.write", "contacts.write"}),
    "search_extended": ALL_READ | {"search.read"},
    "calendar_list": frozenset({"calendars.read"}),
    "search": ALL_READ,
    "tag_list": ALL_READ,
    "highlights": frozenset({"events.read", "contacts.read"}),
    "overlay_status": frozenset({"events.read", "tasks.read"}),
    "overlay_search_original": frozenset({"events.read", "tasks.read"}),
    "overlay_upsert": frozenset({"events.write", "tasks.write"}),
    "overlay_clear": frozenset({"events.write", "tasks.write"}),
    "todo_complete": frozenset({"tasks.write"}),
}
for prefix, category in (
    ("event", "events"),
    ("todo", "tasks"),
    ("contact", "contacts"),
    ("comment", "comments"),
):
    reads = ("list",) if prefix == "comment" else ("get", "search", "history")
    writes = (
        ("create", "update", "delete")
        if prefix == "comment"
        else ("create", "update", "delete", "restore")
    )
    for action in reads:
        SYSTEM[f"{prefix}_{action}"] = frozenset({f"{category}.read"})
    for action in writes:
        SYSTEM[f"{prefix}_{action}"] = frozenset({f"{category}.write"})


@dataclass(frozen=True)
class Access:
    """单次请求判定，用版本隔离在途调用。"""

    allowed: frozenset[str]
    projections: frozenset[str]
    contacts: bool
    policy: int
    writes: bool
    scopes: frozenset[str]
    search_kinds: frozenset[str]
    managed: frozenset[tuple[str, str]]


async def _versions(session: AsyncSession, keys: list[str], *, lock: bool) -> dict[str, int]:
    if lock:
        for key in sorted(keys):
            await session.execute(
                text(
                    "SELECT pg_advisory_xact_lock_shared(hashtextextended('mcp.policy.' || :key, 0))"
                ),
                {"key": key},
            )
    rows = await session.execute(
        select(McpPolicyVersion.key, McpPolicyVersion.version).where(McpPolicyVersion.key.in_(keys))
    )
    return dict(rows.tuples().all())


async def plugin_scopes(
    session: AsyncSession, user_id: int, *, lock: bool = False, management: bool = True
) -> dict[str, str]:
    """每个插件的读、写分别绑定本次工具集合、代码版本及管理员和本人授权代次。"""
    result: dict[str, str] = {}
    service = PluginSettingsService()
    for pid, plugin in sorted(get_loaded_plugins().plugins.items()):
        tools = plugin.context.mcp_tools
        if not tools and not management:
            continue
        personal = f"{pid}:{user_id}"
        versions = await _versions(session, [pid, personal], lock=lock)
        if management:
            access = await personal_access(session, user_id, pid)
            if access:
                for mode, scope in access.grants.items():
                    result[f"personal:{pid}:{mode}"] = scope
        if not tools:
            continue
        enabled = await session.scalar(
            select(AppSetting.value).where(AppSetting.key == f"plugin.{pid}.enabled")
        )
        if enabled is False or not await service.is_user_authorized(session, pid, user_id):
            continue
        contract = (
            user_id,
            plugin.info.version,
            plugin.info.origin,
            plugin.context.mcp_revision,
            sorted((t.name, t.write) for t in tools),
            versions.get(pid, 0),
            versions.get(personal, 0),
        )
        digest = hashlib.sha256(repr(contract).encode()).hexdigest()[:32]
        # 只开放已审阅的固定搜索投影，独立于旧版 ping 工具的授权。
        if (
            pid == "example"
            and plugin.info.origin == "in-tree"
            and plugin.context.mcp_revision
            == "f926927dae5f7652c98b3824ce039291ed7a43f6f9eda8b94bdbc828bac2f24d"
            and any(item.kind == "plugin_example_ping" for item in plugin.context.search_kinds)
        ):
            result["search:plugin_example_ping"] = f"plugin:{pid}:search:{digest}"
        for tool in tools:
            mode = "write" if tool.write else "read"
            result[mcp_tool_name(pid, tool.name)] = f"plugin:{pid}:{mode}:{digest}"
    return result


async def validate_scopes(session: AsyncSession, user_id: int, scopes: list[str]) -> None:
    """只接受本人的有效授权。写操作会返回对象，须同时勾选读取。"""
    allowed = set(LEGACY) | {
        "preferences.read",
        "preferences.write",
        "projects.read",
        "projects.write",
        "time.read",
        "time.write",
        "tags.read",
        "tags.write",
        "trash.read",
        "search.read",
    }
    if any(s.startswith("plugin:") for s in scopes):
        allowed.update((await plugin_scopes(session, user_id, lock=True)).values())
    if len(set(scopes)) != len(scopes) or not set(scopes) <= allowed:
        raise InvalidPayloadError("MCP 授权不可用，请刷新后重新选择")
    for scope in scopes:
        if scope.endswith(".write") and scope.removesuffix(".write") + ".read" not in scopes:
            raise InvalidPayloadError("写入需要对应的读取权限")
        if scope.startswith("plugin:"):
            _, pid, mode, digest = scope.split(":")
            if mode in MANAGEMENT.values():
                if mode == "configure" and f"plugin:{pid}:options:{digest}" not in scopes:
                    raise InvalidPayloadError("设置写入需授权读取")
                if mode == "toggle" and f"plugin:{pid}:status:{digest}" not in scopes:
                    raise InvalidPayloadError("启停需授权查看状态")
                continue
            loaded = get_loaded_plugins().plugins[pid]
            if loaded.context.v2_scopes and "calendars.read" not in scopes:
                raise InvalidPayloadError("日历工具需要日历读取权限")


async def authorize(
    session: AsyncSession,
    verified: VerifiedMcpToken,
    *,
    tool: str | None,
    lock: bool = False,
    target_plugin: str | None = None,
) -> Access:
    """按数据库当前状态裁决。提交时锁住账号、令牌和相关策略直至事务结束。"""
    owner = select(User.id).where(
        User.id == verified.user_id, User.is_active, User.deleted_at.is_(None)
    )
    query = (
        select(McpToken)
        .where(
            McpToken.id == verified.token_id,
            McpToken.user_id == verified.user_id,
            McpToken.revoked_at.is_(None),
            McpToken.key_version == verified.key_version,
            McpToken.scope_version == verified.scope_version,
            McpToken.show_original == verified.show_original,
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        owner = owner.with_for_update(read=True)
        query = query.with_for_update(read=True)
    if not await session.scalar(owner):
        raise NotFoundError("授权已失效")
    row = await session.scalar(query)
    if not row or (row.expires_at and row.expires_at <= get_clock().now()):
        raise NotFoundError("授权已失效")
    version = (await _versions(session, ["*"], lock=lock)).get("*", 0)
    settings = dict(
        (
            await session.execute(
                select(AppSetting.key, AppSetting.value).where(
                    AppSetting.key.in_(
                        ("mcp.enabled", "mcp.write_enabled", "mcp.overlay_tools_enabled")
                    )
                )
            )
        )
        .tuples()
        .all()
    )
    if settings.get("mcp.enabled", True) is not True:
        raise NotFoundError("授权已失效")
    scopes = LEGACY if row.scopes is None else frozenset(row.scopes)
    projections: set[str] = set()
    allowed = {name for name, required in SYSTEM.items() if required <= scopes}
    if verified.show_original or not settings.get("mcp.overlay_tools_enabled", True):
        allowed = {name for name in allowed if not name.startswith("overlay_")}
    search_kinds: set[str] = set()
    managed: set[tuple[str, str]] = set()
    if tool is None or tool in MANAGEMENT:
        ids = {
            s.split(":")[1]
            for s in scopes
            if s.startswith("plugin:") and s.split(":")[2] in MANAGEMENT.values()
        }
        # 单插件操作只复验目标，避免两个启停事务互等对方的策略锁。
        if tool and tool != "my_plugins":
            ids = {pid for pid in ids if pid == target_plugin}
        for pid in sorted(ids):
            if lock:
                await _versions(session, [pid, f"{pid}:{verified.user_id}"], lock=True)
            access = await personal_access(session, verified.user_id, pid)
            if not access:
                continue
            for name, mode in MANAGEMENT.items():
                if (tool is None or name == tool) and access.grants.get(mode) in scopes:
                    allowed.add(name)
                    managed.add((pid, mode))
    if tool is None or tool == "search_extended" or tool.startswith("plugin_"):
        for name, scope in (
            await plugin_scopes(session, verified.user_id, lock=lock, management=False)
        ).items():
            if name.startswith("search:"):
                if scope in scopes and "search_extended" in allowed:
                    search_kinds.add(name.removeprefix("search:"))
                continue
            pid = scope.split(":")[1]
            plugin = get_loaded_plugins().plugins[pid]
            if plugin.context.v2_scopes:
                if "calendars.read" not in scopes:
                    continue
                projections.add(name)
            if scope in scopes or (
                row.scopes is None
                and name == "plugin_example_ping"
                and plugin.info.origin == "in-tree"
                and plugin.info.version == "0.1.0"
                and plugin.context.mcp_revision
                == "f926927dae5f7652c98b3824ce039291ed7a43f6f9eda8b94bdbc828bac2f24d"
                and not (await _versions(session, [pid, f"{pid}:{verified.user_id}"], lock=False))
            ):
                allowed.add(name)
    if row.expires_at and row.expires_at <= get_clock().now():
        raise NotFoundError("授权已失效")
    return Access(
        frozenset(allowed),
        frozenset(projections),
        "contacts.read" in scopes,
        version,
        settings.get("mcp.write_enabled", True) is True,
        scopes,
        frozenset(search_kinds),
        frozenset(managed),
    )
