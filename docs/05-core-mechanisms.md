# 05 · 核心机制

这份文档定义六个机制的精确规则。它们相互耦合，都在 Phase 0 定稿、Phase 1–2 实现，
之后每个阶段都会引用。

1. [ETag 与并发控制](#1-etag-与并发控制)
2. [sync-token 与增量同步](#2-sync-token-与增量同步)
3. [时间模型](#3-时间模型)
4. [重复日程](#4-重复日程)
5. [历史版本与软删除](#5-历史版本与软删除)
6. [标签与 Compat 合并](#6-标签与-compat-合并)

## 1. ETag 与并发控制

### 计算规则

```text
content_hash = SHA-256( canonical_bytes(raw_data) )
etag         = '"' + content_hash[:32] + '"'
```

- **基于服务器最终保存的字节**，不是客户端发来的字节。经过 Compat 合并或规范化后
  内容变了，ETag 就必须反映变化后的内容，否则客户端会以为自己的版本已被接受。
- Strong ETag，带引号，不加 `W/` 前缀。
- `canonical_bytes` 做的规范化仅限：统一行结束符为 `\r\n`、去掉尾部空行、
  折行统一为 75 字节。**不重排属性顺序，不删除任何字段** —— 否则就违背了
  "原始数据是事实来源"。

### 前置条件语义

| 请求 | 资源存在 | 资源不存在（含 tombstone） |
|---|---|---|
| `PUT` 无 If-* | 200 覆盖 | 201 创建 |
| `PUT` `If-None-Match: *` | **412** | 201 创建 |
| `PUT` `If-Match: "x"` 且匹配 | 200/204 更新 | — |
| `PUT` `If-Match: "x"` 不匹配 | **412** | **412** |
| `PUT` `If-Match: *` | 200 更新 | **412** |
| `DELETE` `If-Match` 不匹配 | **412** | **412** |
| `GET` `If-None-Match` 匹配 | **304** | — |

要防的场景就是[产品定义](00-product.md)第十七节写的：

```text
iPad 读到 v1  →  Web UI 改成 v2  →  iPad 用 v1 覆盖  →  v2 丢失
```

因此 REST 与 MCP 的更新接口也要支持 `If-Match` / `base_etag`，
而不是只有 DAV 才做并发控制。

### 幂等短路

若新内容的 `content_hash` 与当前版本相同：

- 不写 `resource_versions`
- 不写 `collection_changes`（**不推高 sync_seq**）
- 返回现有 ETag，状态码 `200`/`204`

这条很重要：客户端重传（尤其 Apple 在网络抖动后会重传）不应该导致所有其它客户端
被迫重新同步整个集合。

### 覆盖层视图的 ETag

只读集合的 **原文** ETag 仍按上一节从 `raw_data` 计算。

**覆盖后视图**（REST 会话、默认 DAV/MCP 令牌）的 ETag 必须随 sidecar 覆盖层变化，
例如组合原文 etag 与该 UID 的 overlay 代数。`If-Match` 对覆盖层写入匹配合成 ETag。
覆盖层写入 **不得** 改变原文 `dav_resources.etag`，也不得推高原集合 `sync_seq`。
原文视图凭据仍只用 `sync_seq`；覆盖后视图的 sync-token 另编码 overlay 代数。
见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

## 2. sync-token 与增量同步

### token 格式

RFC 6578 要求 sync-token 是一个 URI：

```text
http://meridian.local/ns/sync/{collection_id}/{seq}
```

编解码集中在 `domain/sync_journal`。解析失败、collection 不匹配、
或 `seq < collection.min_valid_seq` 时，返回：

```xml
<D:error xmlns:D="DAV:"><D:valid-sync-token/></D:error>
```

HTTP `403`，客户端会退回全量同步。

### seq 的产生

在写入事务内：

```sql
UPDATE dav_collections
   SET sync_seq = sync_seq + 1, updated_at = NOW()
 WHERE id = :collection_id
RETURNING sync_seq;
```

这条 `UPDATE` 顺带对 collection 行加了排他锁，因此：

- 同一 collection 的并发写入被串行化，`seq` 严格递增且**无空洞**；
- 事务回滚时 `seq` 一起回滚，不会出现"分配了但没用"的号。

绝不能用 PostgreSQL sequence 或 `BIGSERIAL` 生成 `seq` —— 它们不受事务回滚约束，
会产生空洞，客户端拿到 `seq=1005` 后就再也看不到那条回滚重试后写成 `1006` 的记录之前的空档。

### sync-collection 响应

```text
输入: sync-token = .../{seq0},  limit?
查询: SELECT ... FROM collection_changes
      WHERE collection_id = :c AND seq > :seq0
      ORDER BY seq
      -- 同一 href 多次变更只取最后一次
输出:
  · change_type create/update → 200 + 该资源的 etag（含请求的属性）
  · change_type delete        → 404 status（tombstone）
  · sync-token = .../{max(seq)}
```

同一资源在窗口内被多次修改时，只返回最终状态；若最终状态是 delete，只返回 404 项。
这是通过 `DISTINCT ON (href) ... ORDER BY href, seq DESC` 实现的。

`limit` 被请求时，返回部分结果并给出中间 token，同时带上
`<D:number-of-matches-within-limits>`；客户端会再发一次请求继续。

### CTag

部分老客户端不用 sync-collection，靠 `getctag` 轮询判断集合是否变化：

```text
getctag = str(collection.sync_seq)
```

免费获得，必须实现。

### tombstone 保留期

`collection_changes` 只保留 90 天。清理时把 `dav_collections.min_valid_seq`
抬到被清理的最大 `seq`，超期 token 会得到 `valid-sync-token` 错误而全量重同步。
这是标准且安全的降级。

## 3. 时间模型

`dtstart TIMESTAMP` 一列表达不了 iCalendar 的时间语义。必须显式区分四种：

| time_type | iCalendar 形式 | 语义 | 存储 |
|---|---|---|---|
| `date` | `DTSTART;VALUE=DATE:20260817` | 全天，无时刻 | `dtstart_local` = 00:00，`dtstart_utc` = 按 `default_tzid` 归一化 |
| `floating` | `DTSTART:20260817T090000` | 墙上时间，跟随观察者所在时区 | `dtstart_local` 为准，`dtstart_utc` 按 `default_tzid` 计算（仅供排序） |
| `zoned` | `DTSTART;TZID=America/Toronto:20260817T090000` | 指定时区的绝对时刻 | `tzid` + 两列都填 |
| `utc` | `DTSTART:20260817T130000Z` | 绝对时刻 | `tzid = 'UTC'`，两列都填 |

规则：

- `dtstart_utc` **只用于排序与范围查询**，绝不用于回显。UI 显示一律用
  `dtstart_local` + `time_type` + `tzid` 重建。
- 全天事件的 `DTEND` 是**排他**的（8/17 全天 → `DTEND;VALUE=DATE:20260818`）。
  投影时保持排他语义，UI 层再减一天显示。这是全天事件"差一天"bug 的唯一来源，
  必须在单测里锁死。
- `floating` 的归一化依赖 `users.default_tzid`。用户改时区后需要 `reindex`
  重算 floating 事件的 `*_utc` 列 —— 这是设计上接受的代价，因为改时区很罕见。
- 缺失 `DTEND`/`DURATION` 时按 RFC 5545 推导：`date` 类型 +1 天，其它 +0（零长度）。
- 代码里**禁止** `datetime.now()`、`datetime.utcnow()`、naive datetime 参与比较。
  统一用 `core/clock.py` 的可注入时钟，ruff 的 `DTZ` 规则已开启做强制。
- `VTIMEZONE` 组件原样保留在 `raw_ical` 中。服务器解析时优先用 IANA 时区数据库
  （`tzdata`），仅当 `TZID` 不是有效 IANA 名称时才回退到解析内嵌 `VTIMEZONE`
  （Outlook 风格的 `TZID` 常见于此）。

## 4. 重复日程

### 存储原则

```text
1 DAV Resource  =  1 .ics 文件  =  1 UID
                        │
        ┌───────────────┴────────────────┐
        │                                │
   Master Component              Override Components
   (VEVENT, 无 RECURRENCE-ID)    (VEVENT, 各带 RECURRENCE-ID)
   RRULE / RDATE / EXDATE
```

一个 `.ics` 文件内可以有多个同 UID 的 `VEVENT`。它们**必须**存在同一个
`dav_resources` 行的 `raw_data` 里，绝不能拆成多行。

客户端"只改这一次"的操作，表现为在同一个 `.ics` 里新增一个带 `RECURRENCE-ID`
的 override 组件后整体 `PUT`。服务器只要不拆分资源，这件事就自然正确。

只读日历上的「只改这一次 / 此次及以后 / 全部」走 sidecar 覆盖层，**禁止**往原文
`raw_data` 写 `RECURRENCE-ID` / `EXDATE`，也禁止拆只读 UID。ICS 例外与覆盖层窗口
是两套东西，apply 时叠在展开结果上。见 [ADR 0014](adr/0014-readonly-calendar-overlay.md)。

### 覆盖层查看与恢复

只读来源的事件和待办分别使用 `/api/v1/events` 和 `/api/v1/tasks` 下的接口：

- `GET /{resource_id}/overlay/original` 可传 `recurrence_id`，返回来源实例、覆盖后的各字段、可恢复窗口及同一快照的 ETag。原文取自当前来源。
- `POST /{resource_id}/overlay/clear` 可指定 `scope`、`recurrence_id` 和 `fields`。省略 scope 沿用整 UID 清除；`this` 精确匹配该实例，`this_and_future` 精确匹配所选起点的窗口，`all` 恢复该 UID 的所有补丁和隐藏窗口。字段恢复只作用于补丁；省略 fields 则清除匹配的整行。指定 scope 的恢复保留覆盖层新增项及其评论。Web 面板通过 `If-Match` 提交对比时的 ETag，收到 `412` 后重新加载对比。时间字段 `dtstart`、`dtend`、`due`、`tzid`、`time_type` 作为一组恢复，避免留下不一致的时间值。待办的状态、完成百分比和完成时间也作为一组恢复。
- `GET /api/v1/calendars/overlays/hidden` 列出当前用户的隐藏行；`POST /{events|tasks}/overlay/{overlay_id}/restore` 恢复指定隐藏行。来源已删除时仍可列出孤儿隐藏行，资源信息为空；集合同时支持事件和待办而来源已不存在时，无法确定类型，恢复会报冲突。
- 恢复成功返回短期 `undo_token`，通过 `POST /{events|tasks}/overlay/undo` 撤销。令牌有效期为五分钟，限定用户、类型和 UID；同一 UID 后续覆盖写入或再次恢复会使旧令牌失效。迁移 `0044` 创建 `calendar_overlay_undo`，记录用户、集合、UID 和修订号，并在恢复时清理过期标记。恢复与撤销同时推进集合及 UID 视图修订号，保留重叠窗口原有的合并优先级。

Web 详情中的覆盖信息面板可对比当前值与来源、只看差异，选择可用窗口恢复字段或整项；时间恢复按上述字段组进行。隐藏项列表支持确认恢复及短期撤销。覆盖层新增项可通过 `DELETE /api/v1/calendars/{collection_id}/overlays/add?uid=…` 删除。此操作使用新增项的 ETag，并保留同 UID 的来源资源及其覆盖行。

当前限制：覆盖层只保存修改值，不保存修改时的原文字段基线，也没有覆盖层历史或自动回收孤儿覆盖层的机制；生成集合与外部集合一样采用只读来源覆盖机制。后续若要判断来源是否与用户修改发生冲突，可在新建覆盖时保存被修改字段的原文基线；这需要另行设计迁移和历史数据处理。

### 展开窗口

`calendar_occurrences` 维护一个滑动窗口：

```text
[ now - OCCURRENCE_PAST_WINDOW , now + OCCURRENCE_FUTURE_WINDOW ]
默认: [ now - 1 year , now + 2 years ]
```

- 写入时：只展开落在窗口内的实例。
- 每天一个 job 滚动窗口，为无限重复事件补展开新进入窗口的实例。
- 查询超出窗口时：**不查表**，回落到实时展开 RRULE。
  `EventService.list_occurrences()` 负责这个判断，调用方无感。
- 无限重复（无 `UNTIL`/`COUNT`）的 `recurrence_until` 存 NULL，
  查询时必须把 NULL 当作"无穷大"处理。

### 展开正确性要点

- `EXDATE` 必须按值类型精确匹配（`DATE` 与 `DATE-TIME` 不能混比）。
- 带 `RECURRENCE-ID` 的 override 会**取代**该时刻的实例，写 `is_exception = true`；
  override 可以把实例移到窗口外的时间，此时 master 那个时刻的实例要被移除。
- `STATUS:CANCELLED` 的 override 写 `is_cancelled = true` 而不是删除记录，
  UI 与 REPORT 才能正确表现"这次取消了"。
- 跨 DST 边界的展开必须在本地时区做递推、再转 UTC，不能在 UTC 上加固定间隔。
  这一条用 `python-dateutil` 的 `rrule` + 本地时区 `dtstart` 保证。
- 展开数量必须设上限（如单资源 10000 个实例），防止恶意或错误的 RRULE 打爆数据库。

## 5. 历史版本与软删除

### 删除流程

```text
DELETE
  ↓
dav_resources.deleted_at = NOW()          ← 软删除，行保留为 tombstone
  ↓
删除该资源的所有投影行（index / occurrences / tags）
  ↓
resource_versions += { change_type: delete, raw_data: NULL }
  ↓
collection_changes += { change_type: delete }, sync_seq += 1
```

投影行被删除，所以 Web UI 与搜索立刻看不到它；`raw_data` 仍在
`dav_resources` 与上一条 `resource_versions` 里，所以可恢复。

### 恢复（回收站）

```text
restore
  ↓
deleted_at = NULL，raw_data 取自最后一个非 delete 版本
  ↓
重建投影
  ↓
resource_versions += { change_type: restore, restored_from: N }
  ↓
collection_changes += { change_type: create }, sync_seq += 1
```

对客户端而言，恢复表现为一个新建资源 —— 语义正确，因为客户端此前已经把它删掉了。

### 单对象回滚

```text
选择 Version 6  →  以 Version 6 的 raw_data 走一遍完整写入管线
                →  产生 Version 9（change_type = restore, restored_from = 6）
```

历史永远只追加，回滚本身可以再被回滚。

### 版本号

`version_no` 从 1 开始，在写入事务内用
`SELECT coalesce(max(version_no), 0) + 1 FROM resource_versions WHERE resource_id = :id`
取得。此时 `dav_resources` 行已被 `FOR UPDATE` 锁住，因此不会冲突；
唯一索引 `(resource_id, version_no)` 是兜底。

## 6. 标签与 Compat 合并

### 标签映射

```text
raw_ical: CATEGORIES:STUDY,AMC10,MATH
              │
              ├─→ 归一化 name: study / amc10 / math   （小写、trim、内部空格转 -）
              └─→ display_name 取首次出现的原始写法：STUDY / AMC10 / MATH
```

- 权威存储永远是 `CATEGORIES`，`tags` / `resource_tags` 是索引。
- 重命名标签 = 重写所有相关资源的 `CATEGORIES` 并走写入管线（会产生历史版本与同步事件）。
  这是正确的，因为标签数据真的存在每个 `.ics` 里。
- 删除标签只解除关联并移除 `CATEGORIES` 中的对应项。

### `#tag` 输入语法

只在**输入侧**生效，是语法糖，不是存储格式：

```text
输入: 完成 AMC 数论练习 #study #AMC
      ↓ domain/tags 解析
SUMMARY    = 完成 AMC 数论练习
CATEGORIES = STUDY,AMC
```

规则：

- 只识别出现在字符串**末尾连续段**的 `#tag`，避免把正文里的 `#1 号` 误当标签。
- 只从事件/待办 **SUMMARY** 和联系人 **FN** 抽取。联系人 **NOTE** 与事件/待办
  **DESCRIPTION** 不剥 `#tag`（正文里的 `#` 是 Markdown，见 [ADR 0015](adr/0015-markdown-details.md)）。
- 反向输出时**不**把标签拼回 SUMMARY。[产品定义](00-product.md)第八节第 3 小节明确否决了
  标题双向还原方案，理由是无法区分"用户删了标签"和"客户端不支持该字段"。

### Compat 视图的字段级合并

Compat DAV 的 `PUT` 不是整体替换，而是：

```text
old_raw (服务器现有)  +  new_raw (客户端提交)  →  merged_raw
```

| 字段类别 | 例子 | 合并策略 |
|---|---|---|
| Compat 可写 | `SUMMARY` `DESCRIPTION` `LOCATION` `DTSTART` `DTEND` `DUE` `STATUS` `PRIORITY` 基础 `RRULE` `VALARM` | 采用客户端值；客户端显式置空则置空 |
| Compat 不暴露 | `CATEGORIES` `X-*` `RELATED-TO` `ATTACH` 复杂 `RRULE` 参数 `RECURRENCE-ID` override | 客户端未提供 → 从 old_raw 保留；客户端提供了 → 采用客户端值 |
| 服务器管理 | `UID` `SEQUENCE` `DTSTAMP` `LAST-MODIFIED` `PRODID` | 服务器决定 |

判定"客户端未提供"依据的是**该字段在 Compat 投影中是否被暴露过**，
而不是"客户端这次没发"。因为 Compat 投影根本没给客户端看 `CATEGORIES`，
它当然发不回来 —— 这不是删除意图。

Full DAV 的 `PUT` 不做合并，直接采纳客户端提交的内容。
因为 Full 视图把所有字段都给了客户端，客户端不回传就是真的删除。

合并函数必须是纯函数 `merge(old_bytes, new_bytes, profile) -> bytes`，
放在 `formats/ical/merge.py`，用大量样本单测覆盖 —— 这是最容易静默吃数据的地方。

### Client Profile

按 `User-Agent` 匹配到 `apple` / `korganizer` / `android_generic` / `legacy` / `default`。
Profile **只能**影响两件事：

1. 输出投影（哪些字段暴露、如何折行、是否内联 `VTIMEZONE`）；
2. 请求容错（接受某些非标准写法）。

Profile **绝不允许**影响 `raw_data` 的存储内容。任何"给某个客户端存一份特殊数据"的想法
都要在 code review 里被拒绝。
