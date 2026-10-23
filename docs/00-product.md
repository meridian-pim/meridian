# 自研 CalDAV / CardDAV 个人信息管理服务器

> 本文档是 Meridian 的**产品定义与总计划书**（由仓库根 README 迁入）。
> 配置、启动与测试见仓库根目录 [README.md](../README.md)；工程文档索引见 [README.md](README.md)。
> 实现与本文不一致时，先判断是实现错了还是设计需要修订；修订设计走 [ADR](adr/)。


## 一、项目目标

开发一套自托管的个人信息管理服务器，以 **日历、待办和联系人** 为核心，同时提供标准 DAV 协议、Web UI、REST API 和 MCP 接口。

系统主要面向个人与同实例多账号使用：管理员开通用户，各人数据隔离。
`/app` 与 `/admin` 分开只是界面分区。实例级产品配置仍是全局一份（`app_settings`），
不为每人复制注册表。日历共享、邀请、协作编辑与 ACL 另立需求，不在当前口径内。

总体目标不是简单实现一个日历网页，而是形成统一的 Personal Information Server：

```text
                       PIM Server
                           │
        ┌──────────────────┼──────────────────┐
        │                  │                  │
     Calendar             Tasks            Contacts
        │                  │                  │
        └──────────────────┼──────────────────┘
                           │
                    Unified Domain Layer
                           │
       ┌──────────┬────────┼─────────┬──────────┐
       │          │        │         │          │
     CalDAV     CardDAV   REST      MCP       Web UI
       │          │
 Apple / Android / KDE / 第三方客户端
```

系统重点解决：

- 标准 CalDAV / CardDAV 同步
- Apple 客户端兼容
- 日历、待办、联系人统一管理
- 单条记录历史版本与回滚
- 标签、搜索等增强功能
- 外部 CalDAV 单向聚合
- Hermes 等 Agent 直接调用
- 完整用户 Web UI
- 小窗口桌面展示模式

---

# 二、现有方案痛点

当前使用基于 PHP 的开源 CalDAV 项目，主要存在以下问题：

- 使用 SQLite，数据管理能力有限
- 没有完善的历史记录与单对象回滚机制
- 删除后无法方便恢复
- CalDAV / CardDAV 功能支持不完整
- ETag、sync-token 等同步能力不够完善
- 对 iOS / iPadOS / macOS 客户端兼容性不够稳定
- 只有简单管理 UI，没有真正可日常使用的用户 Web UI
- 日历、待办、联系人之间缺少统一数据层
- 缺少全文搜索和标签体系
- 无 REST API / MCP 接口
- 无法方便聚合其他 CalDAV 服务中的日程

因此计划重新实现一套统一、自托管、可扩展的系统。

---

# 三、核心设计原则

## 1. 标准协议优先

优先遵循：

- RFC 4791 — CalDAV
- RFC 6352 — CardDAV
- RFC 5545 — iCalendar
- RFC 6350 — vCard 4.0
- RFC 6578 — WebDAV Sync
- RFC 6764 — CalDAV / CardDAV 服务发现

优先保证以下客户端正常工作：

### 第一优先级

- iPhone / iPad
- macOS Calendar / Reminders / Contacts
- Android + DAV 同步工具
- KDE KOrganizer / KAddressBook

### 第二优先级

- Thunderbird
- Windows 第三方 DAV 客户端
- Web UI

Outlook 不作为第一阶段核心兼容目标，可通过第三方 CalDAV/CardDAV 插件使用。

---

## 2. 原始协议数据为最终事实来源

日历和联系人数据均采用：

```text
Raw Data
   +
Parsed Projection
```

结构。

### 日历

保存完整：

```text
raw_ical
```

包括：

- VEVENT
- VTODO
- VALARM
- RRULE
- RECURRENCE-ID
- VTIMEZONE
- CATEGORIES
- Apple / Mozilla 等客户端扩展字段
- 未识别的 X-* 属性

### 联系人

保存完整：

```text
raw_vcard
```

数据库中额外保存解析后的索引字段，用于：

- Web UI
- 搜索
- MCP
- REST API
- 日期范围查询
- 标签筛选

原则：

> 不因为服务器当前“不认识”某个 iCalendar / vCard 字段，就在客户端同步后将其删除。

---

## 3. 单一 Domain Layer

所有入口统一操作同一套业务逻辑：

```text
CalDAV ─────┐
CardDAV ────┤
REST ───────┤
MCP ────────┼── Domain Service ── PostgreSQL
Web UI ─────┤
External ───┘
```

不允许：

```text
CalDAV → 直接 SQL

REST → 另一套 SQL

MCP → 再写一套 SQL
```

避免不同入口产生不同的数据行为。

---

# 四、总体技术架构

## 1. 后端

采用：

- Python
- FastAPI
- asyncio
- SQLAlchemy 2.x / asyncpg
- PostgreSQL

应用内部主要模块：

```text
app/
├── dav/
│   ├── webdav/
│   ├── caldav/
│   └── carddav/
│
├── domain/
│   ├── calendars/
│   ├── events/
│   ├── tasks/
│   ├── contacts/
│   ├── tags/
│   ├── history/
│   └── search/
│
├── api/
│   └── REST
│
├── mcp/
│
├── sync/
│   └── external CalDAV/CardDAV
│
├── jobs/
│
└── web/
```

---

## 2. 前端

确定采用：

- Vue 3
- TypeScript
- TailwindCSS
- Pinia

一个前端项目，提供三个布局：

```text
/app
/admin
/widget
```

不拆成多个独立前端项目。

---

## 3. 数据库

直接使用服务器现有 PostgreSQL。

程序本身不打包 PostgreSQL。

部署结构：

```text
┌──────────────────────────────┐
│        Application Docker    │
│                              │
│ FastAPI                      │
│ CalDAV / CardDAV             │
│ REST                         │
│ MCP                          │
│ Vue Static Files             │
│ Background Jobs              │
└──────────────┬───────────────┘
               │
               │ TCP
               ▼
       Existing PostgreSQL
```

第一阶段不引入：

- Elasticsearch
- Redis
- Celery
- 独立消息队列
- 微服务

搜索全部使用 PostgreSQL。

---

# 五、CalDAV 功能

## 1. Calendar Discovery

完整实现标准发现流程：

```text
/.well-known/caldav
        ↓
principal
        ↓
calendar-home-set
        ↓
calendar collections
```

支持：

- OPTIONS
- PROPFIND
- PROPPATCH
- REPORT
- GET
- PUT
- DELETE
- MKCALENDAR

重点支持：

- calendar-query
- calendar-multiget
- sync-collection
- ETag
- sync-token

---

# 六、日历与待办设计

## 1. 默认日历策略

不再默认按照：

```text
工作
生活
学习
```

建立多个日历。

默认只创建一个主要日历：

```text
Calendar
```

工作、学习、个人、硬件、考试等内容优先使用标签区分。

例如：

```text
#work
#study
#AMC
#hardware
#important
```

---

## 2. 多日历仍然保留

CalDAV 本身继续完整支持多个 Calendar Collection。

主要用于真正相互独立的数据源，例如：

```text
Calendar
    本地主日历，可读写

Highlights
    系统派生（生日、纪念日等），只读

External - School
    外部 CalDAV 镜像，只读

External - XXX
    其他外部日历，只读
```

客户端只需要添加一次 CalDAV 账户，由服务器通过 `calendar-home-set` 自动暴露所有日历。

---

## 3. VEVENT 与 VTODO

默认主 Calendar Collection 可以同时支持：

```text
VEVENT
VTODO
```

不同对象分别存储。

例如：

```text
Calendar/
├── abc123.ics   → VEVENT
├── def456.ics   → VTODO
└── ghi789.ics   → VEVENT
```

Web UI 中则分别通过：

```text
Calendar
Tasks
```

两个用户界面呈现。

---

# 七、标签系统

## 1. 标准表示

事件和待办优先使用 iCalendar 标准：

```text
CATEGORIES
```

例如：

```ics
CATEGORIES:STUDY,AMC10,MATH
```

联系人同样可以使用 vCard：

```text
CATEGORIES
```

因此内部标签体系可统一覆盖：

```text
Event
Todo
Contact
```

---

## 2. 标签数据库

数据库中保存解析后的标签索引。

可实现：

```text
#study
#hardware
#important
```

并支持：

- 单标签筛选
- 多标签 AND
- 多标签 OR
- 排除标签
- 跨日程/待办/联系人搜索

---

## 3. `#tag` 语法

Web UI、REST 和 MCP 可以支持：

```text
#tag
```

作为快捷输入语法。

例如：

```text
完成 AMC 数论练习 #study #AMC
```

服务器自动解析为：

```text
SUMMARY = 完成 AMC 数论练习
CATEGORIES = STUDY,AMC
```

但 `#tag` 不作为真正协议存储格式。

`#tag` 只从事件/待办的 **SUMMARY（标题）** 和联系人的 **FN（姓名）** 末尾解析。
描述（iCalendar `DESCRIPTION`）和备注（vCard `NOTE`）里的 `#` 是 Markdown 语法，
不抽成 `CATEGORIES`。见 [ADR 0015](adr/0015-markdown-details.md)。

## 4. `@关联项` 快捷输入

Web UI 的事件、待办和联系人文本字段可通过 `@` 调用全局搜索，同时关联日程、待办或联系人。
日历/通讯录集合本身不是可关联资源。选中后按纯文本写入原字段：

```text
@项目评审 (event.1.42)
@提交材料 (task.1.87)
@张三 (contact.3.16)
```

标识格式是 `<resource_kind>.<collection_id>.<resource_id>`。名称允许重名且可以被以后修改；
跳转与消歧只依赖括号内标识。该语法是 Web UI 增强，不增加 iCalendar/vCard 私有字段，
因此其它 DAV 客户端仍会看到并完整保留可读纯文本。
描述和备注在 Web 上按 Markdown 编辑/渲染时，`@` 仍按上述纯文本写入同一字段。

---

# 八、Full DAV 与 Compatibility DAV

为了兼顾不同客户端，服务器提供两种 DAV View。

例如：

```text
/dav/
/compat/
```

两者操作同一套底层数据。

---

## 1. Full DAV

完整暴露服务器能力。

支持：

- CATEGORIES
- VALARM
- RRULE
- RECURRENCE-ID
- VTIMEZONE
- VEVENT
- VTODO
- 自定义扩展属性
- 完整 metadata
- 多日历

主要用于：

- Apple
- KDE
- Thunderbird
- 兼容良好的 Android DAV 工具

---

## 2. Compatibility DAV

针对能力较差或行为异常的客户端。

服务器向客户端输出一个保守的数据投影视图。

可写字段主要包括：

```text
SUMMARY
DESCRIPTION
LOCATION
DTSTART
DTEND
DUE
STATUS
基础 RRULE
VALARM
```

服务器内部高级字段例如：

```text
CATEGORIES
custom metadata
历史信息
内部来源信息
```

即使客户端 PUT 回来时未包含，也不会自动删除。

因此：

> Compat DAV 是受控的兼容投影，而不是另一份数据。

Web UI 把事件/待办 `DESCRIPTION` 当作 Markdown **源码**读写（GitLab #24，
[ADR 0015](adr/0015-markdown-details.md)）。其它 DAV 客户端看见的是源码纯文本，
不是渲染后的 HTML。不为此增加 `X-ALT-DESC` 或字段级 content-type。

---

## 3. 不采用标签标题双向还原作为主要方案

不依赖：

```text
SUMMARY:Meeting #work
```

来保存标签。

原因是客户端删除标签后，很难判断是：

- 用户主动删除；
- 客户端不支持该属性；
- 同步过程丢失。

因此高级数据优先由服务器保留。

后续可针对某些具体客户端增加 Client Profile：

```text
apple
korganizer
android_generic
legacy
```

实现针对性兼容。

---

# 九、时间模型

简单的：

```sql
dtstart TIMESTAMP
```

不足以完整表达 iCalendar 时间语义。

需要至少区分：

```text
DATE
FLOATING
TIMEZONE
UTC
```

例如：

### 全天事件

```ics
DTSTART;VALUE=DATE:20260817
```

### Floating Time

```ics
DTSTART:20260817T090000
```

### 指定时区

```ics
DTSTART;TZID=America/Toronto:20260817T090000
```

### UTC

```ics
DTSTART:20260817T130000Z
```

数据库解析索引至少保存：

```text
dtstart
dtend

time_type
tzid
```

但原始时间语义始终保留在：

```text
raw_ical
```

中。

---

# 十、重复日程

完整支持：

- RRULE
- RDATE
- EXDATE
- RECURRENCE-ID
- recurrence exception

原则：

```text
1 DAV Resource
     ↓
1 UID
     ↓
Master Event
+
Recurrence Exceptions
```

不能简单地把每一次重复事件都存成独立主事件。

---

## Occurrence 索引

为了方便 Web UI、MCP 和日期范围查询，可维护：

```text
calendar_occurrences
```

例如：

```text
resource_id
recurrence_id
instance_start
instance_end
is_exception
```

服务器可以预展开：

- 过去一定时间
- 当前时间
- 未来一段时间

但 RRULE 本身仍然是最终数据来源。

---

# 十一、提醒系统

支持标准：

```text
VALARM
```

Web UI 第一阶段主要提供常见选项：

- 无提醒
- 开始时
- 提前 5 分钟
- 提前 10 分钟
- 提前 15 分钟
- 提前 30 分钟
- 提前 1 小时
- 提前 1 天
- 自定义

即使 Web UI 当前无法编辑某些复杂 VALARM，也必须完整保存客户端传来的原始数据。

---

# 十二、联系人系统

不依赖 Bonds。

重新实现一个轻量、易填写的联系人系统。

核心原则：

> 少量固定基础字段 + 任意自定义字段。

---

## 1. 基础字段

主要包括：

```text
姓名
头像

电话 *
邮箱 *
地址 *

公司
职位

生日
纪念日 *

备注

标签 *
自定义字段 *
```

其中 `*` 表示支持多个。

备注在 Web UI 用可视化 Markdown 编辑器（可切纯文本源码）编辑，查看时渲染 GFM；
存储仍是 vCard `NOTE` 文本。其它 CardDAV 客户端看见源码。见 [ADR 0015](adr/0015-markdown-details.md)。

---

## 2. 自定义字段

例如：

```text
GitHub
Discord
Telegram
学校
认识地点
设备
兴趣
关系备注
其他任意信息
```

UI 提供：

```text
+ 添加字段

[字段名] [内容]
```

无需预先设计几十个固定 CRM 字段。

---

## 3. 数据库存储

高频标准字段进行结构化存储：

```text
contact_emails
contact_phones
contact_dates
```

低频自定义字段采用 PostgreSQL：

```text
JSONB
```

例如：

```json
{
  "github": "sun12",
  "discord": "xxxx",
  "school": "xxxx"
}
```

同时完整保存：

```text
raw_vcard
```

---

# 十三、CardDAV

自己实现 CardDAV，不再依赖其他人际关系系统。

支持：

- Address Book Discovery
- PROPFIND
- GET
- PUT
- DELETE
- REPORT
- addressbook-query
- addressbook-multiget
- ETag
- sync-token

同时考虑：

```text
vCard 3.0
vCard 4.0
```

兼容。

---

# 十四、生日、纪念日和重要日期

联系人可以包含：

```text
BDAY
ANNIVERSARY
Custom Dates
```

系统自动生成：

```text
Highlights
```

日历（所有系统派生内容的容器，本阶段先放联系人日期）。

该日历：

```text
只读
系统生成
```

例如：

```text
🎂 Alice 15 岁生日
💍 Alice 5 周年
📌 Other Important Date
```

每年一条独立事件，UID 带年份：

```text
birthday-{contact_uid}-{year}
anniversary-{contact_uid}-{year}
```

联系人日期改变时更新同一组派生事件，不重复生成。
无年份日期不在标题里写年龄。

---

# 十五、历史版本

历史版本与 CalDAV sync-token 完全分开。

历史版本解决：

> 某一条数据过去是什么样，可以恢复到以前的版本。

---

## resource_versions

建议保存：

```text
id
resource_id
version_no

raw_data

etag
content_hash

change_type

actor_type
actor_id

source
client_info

created_at
```

例如：

```text
10:32  Web UI 修改
10:48  iPad 修改
11:05  Hermes MCP 修改
```

支持：

- INSERT
- UPDATE
- DELETE
- RESTORE

---

## 单对象回滚

Web UI 可以查看：

```text
Version 8
Version 7
Version 6
...
```

选择任意版本：

```text
Restore
```

恢复本身生成新的历史版本，而不是直接修改历史数据。

---

# 十六、软删除

所有主要资源支持：

```text
deleted_at
```

删除流程：

```text
DELETE
   ↓
soft delete
   ↓
记录 history
   ↓
写入 sync journal
```

用户可在 Web UI：

```text
回收站
```

中恢复。

---

# 十七、ETag 与并发修改

所有 DAV Resource 使用 strong ETag。

ETag 基于服务器最终保存的实际资源内容计算，例如：

```text
SHA-256(raw bytes)
```

实现：

```text
If-Match
If-None-Match
```

避免：

```text
iPad 读取旧版本
↓
Web UI 修改
↓
iPad 用旧版本覆盖新版本
```

产生 Lost Update。

---

# 十八、sync-token

sync-token 不使用 history 表实现。

单独维护 Collection Change Journal。

例如：

```text
collection_changes
```

字段：

```text
collection_id
seq
resource_id
href
change_type
etag
changed_at
```

例如：

```text
1001 CREATE abc.ics
1002 UPDATE def.ics
1003 DELETE ghi.ics
1004 UPDATE abc.ics
```

客户端持有：

```text
sync-token = xxxx/1001
```

再次同步时服务器只返回：

```text
seq > 1001
```

的变化。

删除资源需要保留同步 tombstone，使离线客户端重新上线后仍能知道该资源已被删除。

---

# 十九、搜索系统

第一阶段全部使用 PostgreSQL。

不使用 Elasticsearch。

主要技术：

- PostgreSQL Full Text Search
- `tsvector`
- GIN
- `pg_trgm`
- JSONB Index
- Array / relation index

---

## 搜索范围

支持：

### 日历

- 标题
- 描述
- 地点
- 标签
- 时间范围
- 状态

### 待办

- 标题
- 内容
- 标签
- 完成状态
- 优先级
- 截止日期

### 联系人

- 姓名
- 电话
- 邮箱
- 公司
- 标签
- 备注
- 自定义字段

---

## 高级查询

例如：

```text
日期范围
+
标签组合
+
关键词
+
状态
+
来源
+
日历
```

MCP 和 Web UI 共用相同 Search Service。

---

# 二十、外部 CalDAV 单向同步

支持配置其他 CalDAV 服务作为外部数据源。

目标是：

> 将学校、其他日历服务或其他系统中的日程自动聚合到本系统。

---

## 1. 同步方向

第一阶段只实现：

```text
External CalDAV
        ↓
Local Server
```

不向外部服务器反向修改。

因此外部 Calendar 在本系统中默认：

```text
只读
```

与「外部同步」不同：内置 **DAV 一次性导入**（`/api/v1/dav-import`）把远端
CalDAV 日历写入**本地可写**集合，凭据只在当次请求体、不落库、不建
`external_sources`、不入队同步任务。导入后可编辑。

---

## 2. 外部日历表现形式

例如：

```text
Calendar
    本地主日历，可写

School
    外部同步，只读

Google / Other
    外部同步，只读

Highlights
    系统生成，只读
```

Web UI 默认可以将所有日历叠加显示。

用户视觉上仍然是一张完整日历。

---

## 3. 同步数据模型

```text
external_sources
```

包括：

```text
id
user_id
name
base_url
username
encrypted_credentials

sync_interval
enabled

last_sync_at
last_success_at
last_error
```

---

```text
external_collections
```

包括：

```text
source_id
remote_href
remote_sync_token
local_collection_id
```

---

## 4. 增量同步

如果远程服务器支持：

```text
sync-collection
```

则使用：

```text
sync-token
```

进行增量同步。

如果不支持，则 fallback：

```text
PROPFIND / calendar-query
        ↓
比较 ETag
        ↓
更新变化资源
```

---

## 5. 外部资源修改

外部同步与 generated 集合的 **原文** 在 Web UI / CalDAV / MCP / REST 中仍只读，
不向远端反向写入（见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)）。

用户要改显示或临时隐藏，走 **覆盖层**（sidecar）：增、藏、改仍绑原 UID；原文更新后，
覆盖层改过的字段继续生效。CalDAV / MCP 令牌可配「显示覆盖前原文」（默认否 = 覆盖后）。
REST 会话始终覆盖后，且始终能改覆盖层。

彻底拆开仍用：

```text
复制到我的日历
```

复制后生成新的本地 UID，与远程资源彻底分离。覆盖层与复制是两条路，不要互相冒充。

---

# 二十一、REST API

提供标准 HTTP API。

例如：

```text
/api/v1/calendars
/api/v1/events
/api/v1/tasks
/api/v1/contacts
/api/v1/tags
/api/v1/search
/api/v1/history
/api/v1/external-sources
```

REST API 与 Web UI 共用。

---

# 二十二、MCP 接口

MCP 独立作为 Domain Layer Adapter。

不允许 MCP 直接访问 PostgreSQL。

主要工具：

## Calendar

```text
calendar_list
event_search
event_get
event_create
event_update
event_delete
event_restore
event_history
overlay_status
overlay_search_original
overlay_upsert
overlay_clear
```

`overlay_*` 仅覆盖后视图的 MCP 令牌、且 `mcp.overlay_tools_enabled` 时出现在 `tools/list`；
未列出时直接 `tools/call` 走未知工具错误，不 404 整个 `/mcp`。
主工具按令牌 `show_original` 合成：覆盖后令牌议程已叠 sidecar，原文令牌看到 raw，
且原文令牌不能改覆盖层。`overlay_upsert` / `overlay_clear` 是写工具，受 `mcp.write_enabled` 约束。

- `overlay_status`：某 UID / 集合上的覆盖层 kind / scope / patch / rev
- `overlay_search_original`：与 `event_search` 同一窗口，但不叠覆盖层
- `overlay_upsert`：`patch` / `hide` / `add`；可选 `client_token` 幂等（scope=工具名）
- `overlay_clear`：清除该 UID 覆盖层；可选 `client_token`

不新开 `/mcp` 路径，不改一等 26 个工具名。

---

## Todo

```text
todo_search
todo_get
todo_create
todo_update
todo_complete
todo_delete
todo_restore
todo_history
```

---

## Contacts

```text
contact_search
contact_get
contact_create
contact_update
contact_delete
contact_restore
contact_history
```

事件、待办、联系人和只读日历 overlay-add 项均支持多条独立评论；重复事件的所有 occurrence 共用系列评论。评论按创建时间展示，可在详情新增、编辑和删除。正文是 Markdown 源码，WebUI 使用现有 Markdown 编辑与渲染组件。评论通过 WebUI、REST API、MCP 访问，不写入 iCalendar `DESCRIPTION` / vCard `NOTE`，不通过 CalDAV / CardDAV 暴露。见 [ADR 0017](adr/0017-resource-comments.md)。

---

## Highlights

```text
highlights
```

---

## Search

可支持：

```text
query
start
end
calendars
tags_any
tags_all
status
source
```

使 Hermes 可以执行：

```text
我今天有什么安排？
```

```text
下周有哪些考试？
```

```text
找一下所有 #AMC 的待办
```

```text
张三生日是什么时候？
```

---

# 二十三、Web UI

Web UI 分为：

```text
用户侧
管理侧
Widget
```

分开是为了日常使用和运维页面不乱。第一版只有一个使用者，两边都能进；
不要把「管理区里的项」预先设计成将来的每用户偏好。

---

# 二十四、用户侧 Web UI

路径：

```text
/app
```

设计风格参考：

- Google Calendar
- Google Contacts
- Google Tasks

但保持简洁。

---

## Calendar

支持：

```text
月
周
日
Agenda
```

功能：

- 创建事件
- 编辑事件
- 拖拽修改时间
- 多日历叠加
- 标签
- 搜索
- 重复事件
- 提醒
- 查看历史版本
- 描述：可视化 Markdown 编辑（可切源码），查看渲染 GFM；存 iCalendar `DESCRIPTION`
- 评论：多条 Markdown 评论，按创建时间展示；支持新增、编辑、删除

---

## Tasks

支持：

```text
Today
Upcoming
All
Completed
```

筛选：

- 标签
- 状态
- 优先级
- 日期

支持直接勾选完成。

描述与日历事件相同：Web 上可视化 Markdown + 源码模式，查看渲染 GFM；存 `DESCRIPTION`。

详情还显示评论列表；重复事件 occurrence 共用系列评论。

---

## Contacts

布局可采用：

```text
联系人列表
      +
联系人详情
```

支持：

- 搜索
- 标签
- 电话
- 邮箱
- 重要日期
- 备注（Web 上可视化 Markdown + 源码模式，查看渲染 GFM；存 vCard `NOTE`）
- 评论：多条 Markdown 评论，按创建时间展示；支持新增、编辑、删除
- 自定义字段
- 历史版本

目标是：

> 比 Bonds 更简单，真正愿意填写。

---

## 全局搜索

用户可以在同一个搜索框中搜索：

```text
Event
Todo
Contact
```

---

# 二十五、管理侧 Web UI

路径：

```text
/admin
```

主要提供：

## System

- 系统状态
- 数据库连接
- 应用版本
- 后台任务状态

## Users

- 用户管理
- 凭证管理
- DAV 权限

即使第一阶段只有一个用户，也保留结构。
`/admin` 不是第二套用户体系。

## DAV

- Calendar Collections
- Address Books
- DAV URL
- Full / Compat 模式
- 客户端访问情况

## External Sync

- 添加同步源
- 修改同步周期
- 手动同步
- 查看上次同步
- 查看错误

## History

- 全局修改记录
- 删除记录
- 恢复记录
- MCP / API / DAV 修改来源

## Debug

开发阶段可提供：

- DAV Request Log
- REPORT 内容
- ETag
- sync-token
- raw ICS
- raw vCard

正式环境允许关闭。

---

# 二十六、小窗口 Widget

独立路径：

```text
/widget
```

专门针对：

```text
400 × 300
500 × 400
桌面角落
iframe
WebView
```

不要直接把完整 Web UI 缩小。

建议布局：

```text
┌───────────────────────────┐
│ Mon Aug 17          10:45 │
├───────────────────────────┤
│ 09:00  Math               │
│ 13:30  Meeting            │
│ 17:00  Exercise           │
├───────────────────────────┤
│ □ Finish AMC practice     │
│ ☑ Backup SSD              │
├───────────────────────────┤
│ 🎂 Alice · Tomorrow       │
└───────────────────────────┘
```

展示：

- 今日日程
- 下一项日程
- 今日待办
- 即将到来的生日/纪念日

自动刷新可采用：

```text
5 分钟轮询
```

后期可升级 WebSocket / SSE。

---

# 二十七、数据库总体设计

推荐结构：

```text
users

dav_collections
dav_resources

calendar_index
calendar_occurrences

contact_index
contact_emails
contact_phones
contact_dates

tags
resource_tags

resource_versions
collection_changes

external_sources
external_collections

audit_log
```

---

# 二十八、核心 DAV Collection 表

示意：

```sql
CREATE TABLE dav_collections (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL,

    type TEXT NOT NULL,
    -- calendar / addressbook

    name TEXT NOT NULL,
    description TEXT,
    color TEXT,

    source_type TEXT NOT NULL DEFAULT 'local',
    -- local / external / generated

    sync_seq BIGINT NOT NULL DEFAULT 0,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);
```

---

# 二十九、核心 DAV Resource 表

```sql
CREATE TABLE dav_resources (
    id BIGSERIAL PRIMARY KEY,

    collection_id BIGINT NOT NULL,

    href TEXT NOT NULL,
    uid TEXT,

    component_type TEXT NOT NULL,
    -- VEVENT / VTODO / VCARD

    raw_data TEXT NOT NULL,

    etag TEXT NOT NULL,
    content_hash TEXT NOT NULL,

    source_type TEXT NOT NULL DEFAULT 'local',
    -- local / external / generated

    external_source_id BIGINT,
    external_href TEXT,
    external_etag TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at TIMESTAMPTZ
);
```

---

# 三十、Calendar Index

数据库投影用于查询，而不是替代 `raw_ical`。

示意：

```text
calendar_index

resource_id

summary
description
location

dtstart
dtend

time_type
tzid

status
priority

is_recurring

search_vector
```

---

# 三十一、联系人索引

```text
contact_index

resource_id
display_name
organization
title
birthday
notes

custom_fields JSONB

search_vector
```

另建：

```text
contact_emails
contact_phones
contact_dates
```

---

# 三十二、版本记录

```text
resource_versions

id
resource_id
version_no

raw_data

etag
content_hash

change_type

actor_type
actor_id

source
client_info

created_at
```

---

# 三十三、同步日志

```text
collection_changes

id
collection_id

seq

resource_id
href

change_type
etag

changed_at
```

---

# 三十四、数据安全

至少实现：

- PostgreSQL 账户使用独立最小权限用户
- 密码不硬编码进镜像
- 使用环境变量 / Docker Secret
- 外部 CalDAV 密码加密保存
- REST / MCP 鉴权
- DAV 独立认证
- CSRF 防护
- iframe 可配置允许来源
- 请求频率限制
- 登录失败限制
- audit log

MCP HTTP Endpoint 不允许公网匿名访问。

---

# 三十五、备份策略

虽然有历史版本，但历史记录不能替代数据库备份。

推荐：

```text
PostgreSQL 定时备份
+
应用配置备份
```

因为所有真实数据均进入 PostgreSQL，因此不需要额外备份大量 `.ics` / `.vcf` 文件。

可额外支持管理员：

```text
Export Calendar → ICS
Export Contacts → VCF
```

方便灾难恢复或迁移。

---

# 三十六、迁移策略

现有 PHP / SQLite 项目数据量不大，因此不需要为了兼容旧系统污染新架构。

迁移方式优先：

```text
旧系统
 ↓
导出 ICS / VCF
 ↓
新系统 Import API
 ↓
Domain Layer
 ↓
PostgreSQL
```

不直接操作新数据库 INSERT。

如旧系统数据价值不高，也可以直接重新开始。

Bonds 当前基本未使用，因此不考虑 Bonds 数据迁移。

---

# 三十七、部署方式

最终确定：

## Docker

只打包应用本身。

```text
pim-server:latest
```

包括：

- FastAPI
- DAV Server
- MCP
- REST
- Vue build
- Scheduler

连接服务器现有 PostgreSQL。

---

## 推荐环境变量

部署不变量（DSN、密钥、日志）。完整列表见仓库 `.env.example`。
产品行为（保留天数、展开窗口、限流）在 Phase 4A 进入数据库注册表，不进 `.env`。

```text
DATABASE_URL

APP_SECRET

BASE_URL

DAV_BASE_URL

MCP_ENABLED

MCP_SECRET

LOG_LEVEL
```

---

## 第一阶段运行方式

建议：

```text
1 Uvicorn worker
```

即可。

因为应用内部存在：

- 外部同步
- 定时任务

避免多个 worker 重复执行任务。

后期需要多 worker 时，可以通过：

```text
PostgreSQL advisory lock
```

保证任务只有一个实例执行。

---

# 三十八、开发阶段划分

## Phase 0 — 架构与数据模型

完成：

- URL Namespace
- DAV Resource Model
- Collection Model
- raw ICS / vCard 设计
- ETag 规则
- sync journal
- history
- 时间模型
- recurrence 模型
- Domain Layer

此阶段优先完成单元测试，不急于开发 UI。

---

## Phase 1 — WebDAV + CalDAV Core

实现：

- OPTIONS
- PROPFIND
- PROPPATCH
- GET
- PUT
- DELETE
- REPORT
- MKCALENDAR
- discovery
- principal
- calendar-home-set

支持：

- VEVENT
- VTODO
- ETag
- If-Match
- If-None-Match

首先测试：

- macOS Calendar
- iPhone / iPad
- KDE KOrganizer

---

## Phase 2 — CalDAV 完整同步能力

实现：

- sync-token
- collection_changes
- tombstone
- calendar-query
- calendar-multiget
- recurrence
- timezone
- VALARM
- 历史版本
- 软删除
- 恢复

同时实现：

```text
Full DAV
Compat DAV
```

基本框架。

---

## Phase 3 — CardDAV

实现：

- Address Book Collection
- vCard 3.0
- vCard 4.0
- addressbook-query
- addressbook-multiget
- sync-token
- 联系人自定义字段
- 联系人标签
- 联系人搜索

---

## Phase 4A — 配置注册表

实现：

- 功能性配置进 `app_settings`
- `.env` 只留环境与密钥
- 运行时修改与 `on_change`
- `meridian config`

## Phase 4B — Highlights

实现：

- Birthday / Anniversary / Custom Dates
- Highlights 派生集合
- 逐年物化事件
- 自动更新
- 防止重复事件

---

## Phase 5 — REST + Search

实现：

- REST API
- PostgreSQL 全文搜索
- 标签过滤
- 日期范围搜索
- 联系人搜索
- 统一 Search Service

---

## Phase 6 — External CalDAV Sync

实现：

- 外部账户配置
- Calendar Discovery
- 首次全量同步
- sync-token 增量同步
- ETag fallback
- 定时任务
- 手动同步
- 错误日志
- 只读外部 Calendar

---

## Phase 7 — MCP

实现：

- MCP Endpoint
- Calendar Tools
- Todo Tools
- Contact Tools
- Search
- History
- Highlights

并与 Hermes Agent 联调。

---

## Phase 8 — 用户 Web UI

实现：

```text
/app/calendar
/app/tasks
/app/contacts
/app/search
```

重点先保证：

> 不依赖原生客户端，仅使用 Web UI 也足够舒服地日常使用。

---

## Phase 9 — 管理 Web UI

实现：

```text
/admin
```

主要包括：

- Users
- DAV
- External Sync
- History
- Logs
- System
- Debug

---

## Phase 10 — Widget

实现：

```text
/widget
```

支持：

- 小窗口
- iframe
- 桌面角落展示
- 今日日程
- 待办
- 生日/纪念日

---

## Phase 11 — Compatibility Test

建立客户端测试矩阵。

### Apple

- iPhone
- iPad
- macOS Calendar
- macOS Reminders
- macOS Contacts

### Android

- 主流第三方 DAV 同步工具

### Linux

- KOrganizer
- KAddressBook
- Thunderbird

### Windows

- 第三方 DAV 客户端
- Web UI

重点测试：

- 首次同步
- 增量同步
- 离线后恢复
- 删除同步
- 多客户端同时修改
- ETag 冲突
- 重复事件
- 时区
- 全天事件
- VALARM
- VTODO
- 标签
- 联系人图片
- 大量数据

---

# 三十九、暂不列入第一版的功能

以下功能第一阶段不作为核心目标：

- CalDAV Scheduling
- 服务端会议邀请发送
- ATTENDEE 自动邮件调度
- 企业级 ACL
- 复杂共享日历
- Elasticsearch
- Redis
- 消息队列
- 微服务
- Bonds 双向同步
- Exchange / Outlook 原生协议
- Google Calendar API 双向同步

但架构不能阻止后续增加这些能力。

---

# 四十、第一版成功标准

第一版可以认为完成的最低标准：

### CalDAV

- iPhone / iPad / macOS 可以正常添加账户
- Calendar 可以正常增删改查
- VTODO 可以同步
- VALARM 正常
- 重复事件正常
- 全天事件正常
- 时区正常
- sync-token 增量同步正常
- ETag 并发控制正常

### CardDAV

- Apple Contacts 可以添加账户
- 联系人正常增删改查
- 电话、邮箱、备注、生日正常
- 标签不丢失
- 自定义未知 vCard 字段不会被服务器洗掉

### 数据

- 每条数据均有历史版本
- 删除可恢复
- 外部修改来源可追踪
- 数据库存储稳定

### 外部同步

- 可以配置一个外部 CalDAV
- 自动定时增量同步
- Web UI 可以叠加显示
- 外部 / generated 事件原文保持只读；覆盖层可增藏改，不写回 `raw_data`

### Web UI

- 可以完全通过 Web 管理 Calendar / Tasks / Contacts
- 手机和桌面均可正常使用
- Widget 可在约 400×300 的窗口正常展示

### Agent

Hermes 可以完成：

```text
查今天日程
查近期待办
创建日程
修改待办
搜索联系人
查询生日
查看历史版本
```

---

# 四十一、最终技术选型

| 项目 | 方案 |
|---|---|
| 后端 | Python + FastAPI |
| 数据库 | 服务器现有 PostgreSQL |
| ORM | SQLAlchemy 2.x |
| PostgreSQL Driver | asyncpg |
| 搜索 | PostgreSQL FTS + GIN + pg_trgm |
| 前端 | Vue 3 + TypeScript |
| CSS | TailwindCSS |
| 状态管理 | Pinia |
| CalDAV | 自研 |
| CardDAV | 自研 |
| 联系人 | 自研轻量模型 |
| MCP | 独立 Adapter |
| REST | FastAPI |
| 外部同步 | 内置后台任务 |
| 部署 | 单 Application Docker |
| PostgreSQL | 外部现有实例 |
| Redis | 不需要 |
| Elasticsearch | 不需要 |
| Bonds | 不依赖 |

---

# 四十二、最终产品形态

```text
                          ┌─────────────────────┐
                          │    PIM Server       │
                          └─────────┬───────────┘
                                    │
            ┌───────────────────────┼───────────────────────┐
            │                       │                       │
        User Web UI             Admin Web UI             Widget
            │                       │                       │
            └───────────────────────┼───────────────────────┘
                                    │
                              Domain Layer
                                    │
        ┌──────────────┬────────────┼────────────┬─────────────┐
        │              │            │            │             │
    Full CalDAV    Compat DAV    CardDAV       REST           MCP
        │              │            │
 Apple / KDE      Legacy Client   Contacts
        │
        └──────────────────────┐
                               │
                         PostgreSQL
                               │
           ┌───────────────────┼──────────────────┐
           │                   │                  │
        Local Data         External DAV      Generated Data
           │                   │                  │
      Calendar/Tasks       School/etc.       Highlights
```

最终目标是形成一个：

> **简单使用、标准协议兼容、数据完全掌握在自己手中，同时又能供 Web UI、各种 DAV 客户端和 AI Agent 共用的个人信息管理服务器。**

系统设计优先保证数据完整性和标准兼容性，同时避免为了“功能齐全”堆积大量日常不会使用的复杂功能。

核心思路可以概括为：

> **底层完整，协议标准，界面简单；高级能力由服务器保存，客户端按能力选择性展示。**
