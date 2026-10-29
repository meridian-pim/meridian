# 插件提醒 API

插件可登记一个提醒类型和/或一个提醒提供商。提醒设置、模板渲染、类型启用状态、用户路由与最终投递由 Meridian 统一管理。

## 登记提醒类型

提醒类型 id 自动使用 `plugin_<插件 id>_<name>` 命名空间。模板只能引用注册时声明的变量，使用 Jinja2 表达式语法；模板在受限沙箱中渲染，不开放函数调用、循环、导入、文件加载或 Python 对象访问。

```python
from meridian.plugins import PluginContext, ReminderVariable


def register(ctx: PluginContext) -> None:
    definition = ctx.register_reminder_type(
        "sync_complete",
        title="同步完成",
        description="远端日历同步结束。",
        variables=(
            ReminderVariable(name="calendar", description="日历名称。"),
            ReminderVariable(name="changed_count", description="更新条数。"),
        ),
        title_template="{{ calendar }} 同步完成",
        body_template="更新了 {{ changed_count }} 条记录。",
    )

    async def on_sync_finished(session, user_id: int, calendar: str, count: int) -> None:
        host = ctx.host(runtime_for_this_job)
        await host.reminders.trigger(
            session,
            user_id,
            definition.id,
            {"calendar": calendar, "changed_count": count},
            event_key=f"sync:{calendar}:{job_run_id}",
        )
```

同一提醒类型的标题和正文模板由用户编辑，并对该类型选择的所有提供商共享。`event_key` 是可选幂等键；插件对同一业务提醒重试时应复用同一个值。

## 登记提醒提供商

提供商回调接收 `ReminderProviderContext`，可使用当前数据库 session、用户 id、已渲染消息和 runtime。管理员通过现有插件启用开关控制提供商是否可用；每位用户还可以在提醒设置中单独启用提供商。

```python
from meridian.plugins import PluginContext, ReminderProviderContext


def register(ctx: PluginContext) -> None:
    async def send(context: ReminderProviderContext) -> None:
        # 使用 context.user_id 读取插件用户设置，再发送 title/body。
        ...

    ctx.register_reminder_provider(
        "example_sink",
        title="示例提醒服务",
        description="示例 provider。",
        sender=send,
    )
```

类型路由和全局提供商开关均启用时，宿主对每个选中的 provider 建立独立 outbox 项。某个 provider 失败会单独重试，不会阻止其它 provider。

## 直接发送已渲染消息

插件也可以绕过提醒类型、模板和类型路由，直接把标题与正文发给用户所有全局启用的 provider：

```python
host = ctx.host(runtime)
await host.reminders.send_direct(
    session,
    user_id,
    "导入完成",
    "通讯录已导入 42 个联系人。",
    event_key=f"import:{import_run_id}",
)
```

直接发送仍会遵守用户的全局 provider 开关与管理员插件启用状态。`event_key` 可用来防止任务重试造成重复通知。

## 资源限制与数据保留

模板输出在渲染过程中限制为 10,000 个字符，提醒变量的文本总量也有上限。每个 SSE 客户端最多缓存 128 条实时事件；队列满时丢弃最旧事件以保留最新状态。每日清理会在提醒创建超过 7 天时终止仍未完成的投递并删除正文；已完成或跳过的提醒正文也只保留 7 天。
