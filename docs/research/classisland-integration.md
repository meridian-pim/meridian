# ClassIsland 与 Meridian 事件同步研究

> 调研日期：2026-10-29
>
> 范围：ClassIsland 官方文档与 `ClassIsland/ClassIsland` 官方仓库；并只读核对 Meridian 当前工作区的 widget、提醒、插件和 live 接口，不是完整 API 审计。
> 代码基线：ClassIsland `master` 当前快照 `235914a2fac1733cc2a169457c7bad4edb2ca2f6`；官方文档源码快照 `classisland-docs-next` 的 `6b254076437bf92107ce9dabefc9b326ef2f0bb2`。本文将**来源直接说明的事实**与**基于事实提出的架构推断**分开。

## 结论

**完整需求应做两侧插件**，职责分开：ClassIsland 插件注册主界面组件并呈现 Meridian 发来的提醒；Meridian 插件注册可按类型路由的 ClassIsland 提供商，并把服务端已触发的提醒送到正在运行的 ClassIsland 客户端。桌面端主动连接 Meridian（例如 SSE），不让 Meridian 服务器反向连入用户电脑。

只做 ClassIsland 插件可以先验证只读数据展示，但无法满足提醒触发逻辑保留在 Meridian 服务端、也无法让 ClassIsland 成为独立的 Meridian 提醒路由。ClassIsland 本机不应另行计算 VALARM 或复制提醒去重逻辑。

建议的数据流：

```mermaid
flowchart LR
    M[Meridian 事件与待办 API] -->|只读令牌 / 定期拉取| S[ClassIsland 插件同步服务]
    S --> C[本机缓存]
    C --> W[自定义主界面组件：当前 / 最近 / 今日]
    M2[Meridian 服务端提醒扫描与 outbox] --> P[Meridian ClassIsland 提醒提供商]
    P -->|用户授权的 SSE / 通知流| R[ClassIsland 插件接收器]
    R --> N[ClassIsland 原生提醒提供方 API]
```

这是**单向展示与提醒投递**：Meridian 是事件、待办和提醒时机的唯一事实源；ClassIsland 展示缓存并呈现服务端已触发的提醒，不在 ClassIsland 里修改 Meridian 数据，也不在本机调度提醒。若以后需要从 ClassIsland 编辑事件，再单独设计双向同步、冲突处理和写权限。

## ClassIsland 侧已具备的能力（官方事实）

### 常驻桌面显示与自定义组件

ClassIsland 的主界面本身就是桌面上的半透明窗口，默认停靠在屏幕上方；用户可调整停靠位置和窗口层级。它通过系统托盘常驻，应用设置也提供开机自启。主界面组件是信息显示的基本单元，用户能添加、排序和配置组件。因此可以把“当前执行的待办”“最近待办”“今日安排”做成 ClassIsland 主界面上的组件，而无需另起一个常驻窗口。[官方基本操作文档](https://docs.classisland.tech/app/basic.html)；[自启动 FAQ](https://docs.classisland.tech/app/faq/faq.html#设置开机自启后开机时-classisland-无法正常自启动)。

插件可以继承 `ComponentBase`，以 `ComponentInfo` 声明组件并通过 `services.AddComponent<T>()` 注册到组件库；若使用 `ComponentBase<TSettings>`，每个摆放到主界面的组件实例有自己的设置。[组件开发文档](https://docs.classisland.tech/dev/components.html#定义组件)；源码：[ComponentBase.cs：`ComponentBase<T>`](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Abstractions/Controls/ComponentBase.cs#L10-L40)、[ComponentRegistryExtensions.cs：`AddComponent`](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Extensions/Registry/ComponentRegistryExtensions.cs#L12-L37)。

组件设置可提供显示模式，例如“当前待办”“下一项”“今日列表”，以及最大条数、是否显示时间和完成项等。**这是实现建议**；官方 API 事实是组件有通用设置模型且各实例设置互相独立。

### 提醒

ClassIsland 的提醒由提醒提供方发出，经提醒主机处理后显示到主界面；请求可包含遮罩、正文、时长及语音等内容。插件通过注册继承自 `NotificationProviderBase` 的 Hosted Service 获得发送能力，并可调用 `ShowNotification` / `ShowNotificationAsync` 提交 `NotificationRequest`。[提醒开发文档](https://docs.classisland.tech/dev/notifications/)；源码：[NotificationProviderBase.cs：提醒发送 API](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Abstractions/Services/NotificationProviders/NotificationProviderBase.cs#L17-L20)、[发送方法](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Abstractions/Services/NotificationProviders/NotificationProviderBase.cs#L119-L147)、[NotificationProviderRegistryExtensions.cs：注册提醒提供方](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Extensions/Registry/NotificationProviderRegistryExtensions.cs#L14-L43)。

因此 ClassIsland 插件可注册自己的提醒提供方和渠道；收到 Meridian 已渲染的消息后，根据提醒类型选择对应渠道，再调用 `ShowNotification`。这能使用 ClassIsland 的遮罩、正文、语音和提醒高级设置。**触发时机、模板渲染和去重仍由 Meridian 负责**；ClassIsland 端只负责接收和呈现，不另建本地提醒定时器。这里的提醒是由 ClassIsland 提醒主机和主界面展示的应用内提醒，不等同于 Windows 系统通知。

Meridian 当前扫描器在服务端处理 `event_alarm` 与 `task_alarm`，只对 VEVENT/VTODO 的 VALARM 触发。若“开始时提醒”指所有事件和待办都在开始时提醒，需要确保它们有零提前量 VALARM，或另行定义服务端自动开始提醒规则；ClassIsland 插件不应自行补出这条规则。

### 插件技术栈与版本

当前 ClassIsland 开发文档描述的主线技术栈为 .NET 8、C#、Avalonia 和依赖注入；插件入口在 `PluginBase.Initialize` 中注册组件、服务等。[开发文档](https://docs.classisland.tech/dev/)；[插件入口类](https://docs.classisland.tech/dev/plugins/plugin-base.html#初始化方法)。官方应用文档明确说明 1.x 与 2.x 插件完全不兼容。[插件使用说明](https://docs.classisland.tech/app/plugin.html#版本差异提示)。官方发布页当前列出 2.1.1.1 为早期预览，并提示生产环境使用稳定版 2.1.0.1；实现时应按用户实际安装版本锁定 SDK，不能仅按 `master` 编译。[官方发布页](https://github.com/ClassIsland/ClassIsland/releases)。

因此，动手前需要确认用户实际安装的 ClassIsland 主版本，并针对该版本的插件 SDK 编译；不要直接复用旧版 WPF/1.x 插件教程。若目标设备仍在 1.x，需另做版本适配评估。

## 跨进程通信与同步边界（官方事实）

ClassIsland 的官方 IPC 使用命名管道和 `dotnetCampus.Ipc`，并提供 .NET 客户端库；文档描述的服务查询、事件订阅和调用均是外部应用与本机 ClassIsland 进程之间的通信。[IPC 总览](https://docs.classisland.tech/dev/ipc/)；[使用 IPC](https://docs.classisland.tech/dev/ipc/ipc.html)；源码：[IpcService.cs：管道提供方](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland/Services/IpcService.cs#L13-L27)。

官方 IPC 概览提到可通过插件扩展 IPC 接口；`IIpcService` 暴露 JSON 路由提供方以及向已连接端广播的 API。[IPC 总览](https://docs.classisland.tech/dev/ipc/)；[IIpcService.cs](https://github.com/ClassIsland/ClassIsland/blob/235914a2fac1733cc2a169457c7bad4edb2ca2f6/ClassIsland.Core/Abstractions/Services/IIpcService.cs#L6-L33)。不过，当前官方 IPC 目录中“扩展 IPC 接口”链接没有目标，具体扩展方式在所查文档中未给出完整操作指南。

**推断与边界：** 这里确认的 ClassIsland 跨进程入口是本机命名管道，不是面向网络客户端的 HTTP/WebSocket Feed。它可供本机 .NET 工具集成，但不适合作为远程 Meridian 服务器直接推送到用户桌面的通道。即使通过自定义 IPC 做到本机调用，它也不能替代 ClassIsland 插件：桌面组件和提醒仍需由 ClassIsland 进程内的插件注册和调用。

## Meridian 当前接口核对

- `GET /api/v1/widget/today` 已提供用户当天事件、待办和重要日期聚合，以及用户时区和下一日历事件信息；widget Bearer token 可只读访问。令牌当前由管理 API 签发，并可限制 CIDR。[`widget.py`](../../src/meridian/api/v1/widget.py)；[`deps.py`](../../src/meridian/api/deps.py)；[`admin.py`](../../src/meridian/api/v1/admin.py)。
- `GET /api/v1/live` 当前仅接受 `meridian_session` 网页会话 cookie，不接受 widget Bearer token。因此 ClassIsland 不能直接用现有只读 widget token 订阅实时提醒。[`live.py`](../../src/meridian/api/v1/live.py)。
- Meridian 已有服务端提醒扫描、用户类型模板与路由、提醒 outbox 和 `ReminderProvider` 插件注册 API。扫描器根据 VALARM 触发 `event_alarm` / `task_alarm`；插件 provider 接收已渲染的提醒内容。可复用这套服务端触发与路由，不需要 ClassIsland 端重做提醒规则。[`scanner.py`](../../src/meridian/domain/reminders/scanner.py)；[`context.py`](../../src/meridian/plugins/context.py)；[`outbox.py`](../../src/meridian/domain/reminders/outbox.py)。

**尚缺的连接面：** Meridian 没有现成的、允许专用只读集成凭据订阅提醒的事件流。完整方案需要 Meridian ClassIsland provider 加上一个由桌面端主动连接、按用户授权的通知流端点。优先使用可单独撤销的专用集成令牌，或明确限定用途的只读 widget token；不要把普通账号密码或完整网页会话 cookie 保存到 ClassIsland。ClassIsland 关闭时没有本机接收端，因此不能显示即时提醒；是否在重连后补发过期提醒，应作为明确的产品策略。按用户此前的要求，默认不在 ClassIsland 本地补发或重新计时。

## 方案比较与推荐

| 方案 | 做法 | 适合条件 | 结论 |
| --- | --- | --- | --- |
| 只做 ClassIsland 插件 | 轮询现有 widget API 并渲染组件；如在本地计时，还需重复实现提醒规则 | 仅做只读显示，或允许提醒判断放在桌面端 | **适合显示验证，不满足当前服务端提醒约束** |
| 双侧插件 | Meridian 插件注册 ReminderProvider 并开放受限通知流；ClassIsland 插件拉取显示数据、主动订阅提醒并调用原生提醒 API | 需要按提醒类型路由，且提醒触发继续由 Meridian 决定 | **推荐完整方案** |
| 只做 Meridian 插件 | Meridian 插件向 ClassIsland 发事件/数据 | 需解决服务器到用户电脑的可达性，且仍没有 ClassIsland 内的组件注册方 | **不完整，不推荐** |

以上比较中，“ClassIsland 插件负责 UI 和本机提醒呈现”由其官方扩展 API 支持；“两侧插件组成完整方案”是结合用户已确认的服务端提醒约束及 Meridian 当前接口状态作出的架构建议。

### MVP 建议

1. ClassIsland 侧做 .NET 插件：后台同步服务、本地缓存、可配置显示模式的自定义组件，以及消息接收服务和 ClassIsland 原生提醒提供方/渠道。不要做本地提醒计时器。
2. 组件使用 Meridian 只读 widget API，通过 HTTPS 和专用只读 token 访问；不要保存 Meridian 管理员密码或完整网页会话。可先轮询 `GET /api/v1/widget/today`，后续按覆盖范围决定是否需要专用 Feed。
3. Meridian 侧插件注册 `classisland` ReminderProvider，并提供由 ClassIsland 主动连接的受限通知流。消息至少携带 notification id、type、已渲染 title/body 和 tag；ClassIsland 根据 type 映射到自己的提醒渠道，并按 id 去重。
4. 明确断线和过期消息策略：ClassIsland 不在线时没有本机显示端；重连后不默认回放过期事件提醒。通知流凭据应可单独撤销，并限制到该用户的只读数据/提醒。
5. 同步是单向展示与提醒投递；MVP 不从 ClassIsland 修改 Meridian 事件，避免双向冲突和误写。

## 仍需在实现前确认

- 用户当前安装的是 ClassIsland 1.x 还是 2.1.x；两个主版本的插件不兼容。
- “事件开始/待办开始提醒”是只对已配置零提前量 VALARM 的条目触发，还是所有带开始时间的事件/待办自动触发。当前 Meridian 扫描器实现的是前者。
- 现有 `/widget/today` 对目标组件是否足够；若需要多日全量列表、增量同步和删除变更，需再审查事件/待办 REST 分页接口并决定是否补专用 Feed。
- 通知流是只在客户端在线时投递，还是要有离线补投；根据此前的产品约束，建议在线才显示且过期提醒不重放。

## 一手来源索引

- [ClassIsland 官方仓库](https://github.com/ClassIsland/ClassIsland)；本次检查的 [固定代码快照](https://github.com/ClassIsland/ClassIsland/tree/235914a2fac1733cc2a169457c7bad4edb2ca2f6)；[官方发布页](https://github.com/ClassIsland/ClassIsland/releases)。
- [ClassIsland 官方文档：插件与跨进程联动](https://docs.classisland.tech/dev/plugins/)、[主界面组件](https://docs.classisland.tech/dev/components.html)、[提醒开发](https://docs.classisland.tech/dev/notifications/)、[IPC](https://docs.classisland.tech/dev/ipc/)。
- [ClassIsland 官方文档源码仓库快照](https://github.com/ClassIsland/classisland-docs-next/tree/6b254076437bf92107ce9dabefc9b326ef2f0bb2)。
