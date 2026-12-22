# 插件客户端 API

插件对外 API 使用宿主统一的用户级 API Token 和权限 scope。每个插件仍拥有自己的
`/api/v1/plugins/{plugin_id}/...` 路径、请求模型与响应协议。

## 客户端 Token

用户在「账户与安全」签发和撤销本人的 Plugin API Token，并为每个 Token 选择标签、权限和
期限（默认 90 天，也可自定义或永久有效）。明文只在本人签发成功的响应中出现一次；数据库
只保存随机密钥的 SHA-256 摘要。Token 通过 `Authorization: Bearer mra_<id>_<secret>` 发送。
管理员仅可跨用户查看元数据并强制撤销，不会收到 Token 明文。
ClassIsland 客户端仅对本机回环地址使用 HTTP；远程服务地址必须使用 HTTPS，以保护 Bearer Token。

Token 绑定单一用户。插件路由的用户身份来自 Token，不接受请求参数切换用户。每次请求都
检查 Token、过期时间、用户有效状态、插件启用状态和路由 scope。Widget Token 仅用于
`/api/v1/widget/...` 看板路由，不是插件客户端凭据。

## 权限登记与路由保护

插件在 `register(ctx)` 中登记权限，并在每条 FastAPI 路由上声明所需权限：

```python
from fastapi import APIRouter, Depends

from meridian.api.deps import require_plugin_scope
from meridian.plugins.context import PluginContext


def register(ctx: PluginContext) -> None:
    ctx.register_api_permission(
        key="schedule.read",
        title="读取日程",
        description="读取插件生成的日程快照。",
    )
    router = APIRouter()

    @router.get("/snapshot", dependencies=[Depends(require_plugin_scope("schedule.read"))])
    async def snapshot() -> dict[str, str]:
        return {"status": "ready"}

    ctx.register_router(router)
```

完整 scope 由宿主生成，例如 `classisland.schedule.read`。宿主启动装配时校验路由是否
声明至少一个已登记 scope；缺少或引用未知 scope 会让插件装配失败，避免开放无保护路由。
客户端 Token 可以只授予所需插件及操作权限。

## 用户与 SDK 数据

路由通过 `ApiPluginPrincipal` 获得 Token 绑定的 `user_id`、`token_id`、`scopes`、
`default_tzid` 和语言偏好。查询插件数据时仍需走宿主 SDK，并传入当前用户 ID；集合归属
会由宿主确认。长连接可每次心跳调用 `principal.is_active()`，让 Token 吊销、过期和用户停用
在连接期间生效；该方法用独立短 session 检查，不会占住原请求的数据库连接。

`PluginEvents.list_occurrence_views(...)` 和 `PluginTasks.list_occurrences(...)` 返回
`PluginOccurrenceView`，字段包含展开后的起止时间、待办截止时间、状态、优先级、完成百分比
和覆盖状态。时间使用与 Widget occurrence 响应一致的 ISO 表示。视图应用覆盖层并且不含
`raw_data`；`overlay_hidden` 仍会明确标记被隐藏实例，插件对外快照应省略该实例。
时间窗口目前按原始 occurrence 索引筛选，之后才应用覆盖层；若 patch 改变 DTSTART / DUE，窗口外移入的实例不会补查，窗口内移出的实例仍可能返回。完整按覆盖后时间重算窗口需另行扩展宿主重复规则查询。

## 插件信任边界

插件由 Meridian 通过 `importlib` 加载，并在宿主 Python 进程中执行。API Token 的 scope 约束插件路由可调用的宿主 API；它不限制插件代码直接使用 Python、进程内对象或操作系统权限，也不构成沙箱。实例管理员应在安装或升级插件前信任其代码来源。当前插件运行时不支持执行不可信的第三方插件。

ClassIsland 示例路由为 `/api/v1/plugins/classisland/sync/snapshot`，使用 `sync.read`
读取自身协议快照；其 SSE 提醒流和 ACK 分别使用 `reminders.read` 与 `reminders.ack`。

## 升级影响

此功能不保留旧 Widget Token 调用插件路由的兼容。ClassIsland 客户端升级后需重新签发并
填写插件 API Token，同时授予对应权限。

## 为当前用户提供同步操作

在插件入口声明 `PLUGIN_API_VERSION = 1`。现有插件未声明版本时仍按 v1 加载。新插件若需要用户先授权，在注册时调用 `ctx.set_user_enabled_default(False)`。现有插件默认沿用实例启用状态，用户可在插件页单独关闭。更改默认值会影响从未保存过个人开关的用户。

下面的回调只演示如何记录用户自己的同步游标。替换为真实数据源时，请先阅读[快照对账](plugin-snapshot.md)。

```python
from meridian.plugins.operations import PluginUserOperations
from meridian.plugins.public import PluginContext

PLUGIN_API_VERSION = 1


async def sync(session, user, runtime):
    storage = PluginUserOperations(user).storage
    cursor = await storage.get(session, "cursor", 0)
    await storage.set(session, "cursor", cursor + 1)
    return {"runs": 1}


def register(ctx: PluginContext):
    ctx.set_user_enabled_default(False)
    ctx.register_user_sync(sync)
```

宿主在插件页提供「立即同步」，通过当前登录会话调用 `POST /api/v1/plugins/{plugin_id}/sync`。个人开关使用 `PATCH /api/v1/plugins/{plugin_id}/enabled`。这两个入口由宿主管理，插件自定义路由请避开它们。同步返回的 `run_state.error_code` 非空表示执行失败。同一插件与用户已有同步在运行时返回 HTTP 409。

定时任务用 `JobContext.session()` 打开短事务，通过 `host.list_enabled_user_ids(session, before_id=...)` 按 ID 降序分页，下一页传上页末尾 ID。每位用户各用一个事务，调用 `PluginUserOperations(host.for_user(user_id)).run_sync(session, runtime, sync)` 复用同一回调、并发锁与运行摘要。插件还应检查该用户是否已经配置数据源。

回调不要提交传入的会话。默认情况下回调失败会回滚本次业务写入。若多个数据源需要各自提交，可在回调中用 `async with plugin_session(session) as stage:` 打开独立事务（从 `meridian.plugins.operations` 导入）。已提交阶段不会随之后的失败回滚，避免在外层和独立事务中写同一行。

实例状态使用 `PluginInstanceStorage(plugin_id)`，用户状态使用上例的 `storage`。每个值最多 64 KiB，按明文 JSON 保存。密码、令牌等凭据请使用秘密设置。安装第三方插件前请了解[同进程权限边界](plugin-permissions-and-rpc.md)。
