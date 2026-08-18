# Phase 4B · Highlights 派生日历

**状态**：代码完成（真机待人工）。

**里程碑 M2 —— 联系人可用。**

## 目标

联系人的生日、纪念日、自定义日期自动出现在一个只读的、系统生成的
`Highlights` 日历里，并通过 CalDAV 同步到所有客户端。
联系人日期变更时更新同一组派生事件，绝不重复生成。

`Highlights` 是**所有系统派生内容的容器**，不只是生日。本阶段只往里面写联系人日期；
以后新增的派生条目直接往同一集合放，不必再开日历。

这是本项目「日历 + 联系人统一数据层」最直接的体现：数据只填一次，两个视图都能用。

## 前置

- Phase 3 代码完成（`contact_dates` 投影可用）。
- [Phase 4A](phase-04a-settings-registry.md) 完成（生成窗口与对账时刻走注册表，
  不进 `.env`）。

## 设计要点（相对旧「一条 YEARLY RRULE」方案）

1. **逐年一条独立 VEVENT**，年龄写进当年的 `SUMMARY`。一条事件一旦写入内容不再随时间漂移。
2. **生成窗口可配**（默认过去 1 年 + 未来 5 年），每日对账自愈：调宽补齐、调窄硬删除。
3. **滑出窗口的事件硬删除**，但必须写 `collection_changes` 的 `delete`，否则客户端不知道没了。
4. **2 月 29 日**在非闰年落到 2 月 28 日，DESCRIPTION 注明实际生日。
5. **无年份日期**用占位年 1604（Apple 约定），不在 SUMMARY 里写年龄。
6. 解析侧修掉 `X-APPLE-OMIT-YEAR`：iPhone 的 `BDAY;X-APPLE-OMIT-YEAR=1604:1604-06-20`
   必须落库为 `year = NULL`，不能生成「422 岁生日」。

## 任务

### 4B.1 生成规则

- [x] `domain/highlights/service.py`（原空包 `domain/important_dates/` 删除或改名为本包）：
      从 `contact_dates` 派生日历事件
- [x] 确定性 UID（带年份，一年一条）：

```text
birthday-{contact_uid}-{year}
anniversary-{contact_uid}-{year}
customdate-{contact_uid}-{slug(label)}-{year}
```

- [x] 确定性 href：`sha256(uid).hexdigest()[:32] + ".ics"`
      （联系人 UID 可能含 `@` 等，不能直接当 href；tombstone 复用同一 href）
- [x] 事件内容：
      - [x] `SUMMARY`：
            - 有年份：`🎂 Alice 15 岁生日` / `💍 Alice 5 周年`
            - 无年份：`🎂 Alice 生日` / `💍 Alice 纪念日`
            - 自定义：`📌 {label}`（有年份时可加「第 N 年」，无则不加）
      - [x] 全天事件（`DTSTART;VALUE=DATE`），排他 `DTEND`（次日）
      - [x] **不写 `RRULE`**
      - [x] `CATEGORIES`：联系人标签（`resource_tags`）+ 固定类型标签
            `Birthday` / `Anniversary` / `Important Date`
      - [x] `X-MERIDIAN-CONTACT-UID` 指回联系人 UID
      - [x] `DESCRIPTION`：有年份写「生于 1998」；2 月 29 日非闰年写明实际日期；
            **不写「今年 N 岁」**（岁数已在 SUMMARY）
      - [x] `TRANSP:TRANSPARENT`、`CALSCALE:GREGORIAN`、
            `PRODID:-//Meridian//Highlights//EN`
      - [x] `DTSTAMP`：新建时取 `clock.now()`；内容比对时剥离 DTSTAMP，
            相同则连 `put` 都不调（避免每年窗口滚动之外的无意义 sync-token 推高）
- [x] 无年份（vCard `--MMDD` 或 `X-APPLE-OMIT-YEAR`）：`DTSTART` 用占位年 **1604**
      的月日，落在窗口内的每一历年各生成一条；SUMMARY 不写年龄
- [x] 2 月 29 日：闰年 2/29，非闰年 2/28；策略写进代码注释并用测试锁定
- [x] `formats/ical/build.py`：基于现有 `CalComponent` / `serialize()` 构造 VEVENT，
      不引入 `icalendar` / `vobject`

### 4B.2 集合与只读约束

- [x] 用户初始化时创建 `highlights` 集合：
      `source_type = 'generated'`，`supported_components = {VEVENT, VTODO}`，
      显示名 `Highlights`。`CollectionService.create_with_slug` 必须能指定
      `source_type`（今日写死 `local`）。
- [x] `ensure_defaults` 调用 `ensure_highlights`；每日对账 / `reindex --highlights`
      对存量用户补建（`ensure_defaults` 目前只在 `create_user` 时跑）。
- [x] 该集合在 DAV / REST / MCP / Web UI 全部只读；
      客户端 `PUT` / `DELETE` / `PROPPATCH`（除 color/order）→ `403`
- [x] `current-user-privilege-set` 报 `read` + `write-properties`
      （Apple 改色前会看权限）。服务端只放行 `calendar-color` / `calendar-order`。
- [x] 生成的资源 `source_type = 'generated'`，
      `generated_from_id` 指向联系人资源，`generated_kind` 为
      `birthday` / `anniversary` / `custom_date`
      （注意：`contact_dates.kind` 用 `custom`，写入资源时映射为 `custom_date`）
- [x] 系统写入通道：仅当 `meta.actor_type == system` 且 `meta.source == job`
      且集合为 `generated` 时跳过 `assert_writable`。DAV/REST/MCP 的 source
      固定为 `dav`/`compat`/`rest`/`mcp`，伪造不了。
- [x] `put(..., generated_from_id=, generated_kind=)` 真正写入这两列。
- [x] `delete(..., hard=True)`：物理删除行（或删投影后删资源行），
      **仍然**追加 `collection_changes(change_type=delete)` 并推高 `sync_seq`。
      只对 generated 集合 + 系统通道开放。不写 `resource_versions` 的内容保留
      （派生数据可重算；若实现成本更高，允许走现有软删再立即 purge 该行，
      但客户端必须能看到 delete）。

### 4B.3 增量重算

- [x] `ResourceService` 对 **addressbook** 的 `put` / `delete` / `restore` 成功后
      `queue_after_commit`：重算该联系人。幂等短路的 put 不排队。
      生成资源自己的 put/delete **不得**再排队（防重入）。
- [x] 钩子在**新** `session_scope` 里跑。factory 放进
      `session.info["meridian_session_factory"]`（`session_scope` 与 DAV `get_session`
      都要塞）。闭包只捕获 int id，不捕获 ORM 实例。
- [x] 钩子 `try/except` + `log.exception`：单个坏联系人不变成 ASGI 错误
      （FastAPI 此时已经把 201 发给客户端）。漂移交给每日对账。
- [x] 重算逻辑（`HighlightsService.reconcile_contact`）：
      - [x] 按用户 tzid + 窗口配置算出目标年份集合
      - [x] 与 `generated_from_id = contact` 的现存资源做差集
      - [x] 缺失 → `put`（完整管线）
      - [x] 多余 / 滑出窗口 / 联系人已无该日期 → `hard delete` + 同步日志
      - [x] 内容变了（改名、改日）→ `put` 同一 href/UID；内容不变（剥掉 DTSTAMP 后
            canonical 相同）→ 跳过
- [x] 联系人被删除 → 其派生事件一并硬删除（带同步日志）
- [x] 联系人被恢复 → 派生事件重新生成
- [x] `jobs/tasks/highlights.py`：登记 `JobDescriptor`，每日全量对账一次
      （默认 02:17，注册表可改）。cron tick 只入队，worker 执行。
      含窗口滚动、孤儿（`generated_from_id` 已被 cleanup 置 NULL）清理、
      存量用户补建集合。按用户 try/except 隔离。
- [x] `meridian reindex --highlights` 读取该 flag（今日 argparse 有
      `--important-dates` 且**忽略**；改为 `--highlights`，可保留旧名作 alias）。
- [x] 4A 描述符本阶段登记：

| key | 默认 | on_change |
|---|---|---|
| `highlights.past_window_years` | 1 | regenerate_highlights |
| `highlights.future_window_years` | 5 | regenerate_highlights |
| `jobs.highlights_hour` / `jobs.highlights_minute` | 2 / 17 | reschedule_jobs |
| `collections.default_highlights_slug` / `_name` | `highlights` / `Highlights` | none（仅新用户） |

窗口从 1+5 改成 0+2：`apply=True` 立即重算；否则下一轮每日对账自愈。
时刻键与其它 cron 任务一样，由 `cron_job_descriptors("highlights", hour=2, minute=17)`
生成两段 key（`jobs.highlights_hour` / `_minute`，以及 `_enabled` / `_max_attempts`），
不要写成 `jobs.highlights.hour`。`.env.example` 旁**不要**再写这些（它们不在 env）。

### 4B.4 vCard 无年份

- [x] `formats/vcard/parse.py`：`BDAY` / `ANNIVERSARY` / `X-ANNIVERSARY` / `X-ABDATE`
      若带 `X-APPLE-OMIT-YEAR=<year>` 且值的年份等于该参数，则 `year=NULL`
- [x] 兜底：年份恰好为 1604 且无该参数时，**不要**自动当无年份
      （真有 1604 年生人的概率极低，但 Apple 的语义靠参数而不是魔法数字）。
      仅当参数存在时视为 omit。
- [x] `version.py` 3.0 ⇄ 4.0：3.0 写出 `BDAY;X-APPLE-OMIT-YEAR=1604:1604-MM-DD`，
      4.0 写出 `--MMDD`
- [x] 单测覆盖 Apple 样例与 `--MMDD`

### 4B.5 测试

- [x] 幂等：冻结时钟，连续重算 5 次，Highlights 集合 `sync_seq` 只在第一次变化
- [x] 改联系人生日（同月日换年，或换日）→ 旧年事件删、新年事件建，不残留第二条
- [x] 删除联系人生日字段 → 窗口内该联系人全部生日事件消失（客户端 sync 能看到 delete）
- [x] 改联系人姓名 → 各年事件 `SUMMARY` 更新，UID 不变
- [x] 无年份生日：窗口内每年一条，SUMMARY 无「N 岁」
- [x] 有年份：2025 年那条是「15 岁」，2026 年那条是「16 岁」，互不改写
- [x] 2 月 29 日：闰年 2/29，2026（非闰）为 2/28
- [x] 只读：DAV PUT/DELETE 403；PROPPATCH color 成功、displayname 403；
      privilege-set 含 `read` 与 `write-properties`、不含 `write-content`
- [x] 联系人删除 / 恢复的级联
- [x] 窗口从未来 5 年改为 1 年 → 多出的年份被硬删除且有 sync 日志
- [x] 100 个联系人（各 1 个生日）首次生成在 2 秒内；稳态重算（无变化）同样
- [x] 真机：iPhone 能看到 `Highlights` 日历且无法编辑事件（可改色）—— 待人工，不挡代码勾选

## 交付物

```text
src/meridian/domain/highlights/**
src/meridian/formats/ical/build.py
src/meridian/jobs/tasks/highlights.py
docs/adr/0005-highlights-yearly-events.md
tests/unit/test_highlights.py
tests/integration/test_highlights.py
tests/dav/test_highlights_dav.py
```

## 验收标准

1. 在 Apple Contacts 里给联系人填生日 → 几秒内 iPhone 日历出现带 🎂 的当年事件。
2. 修改该生日 → 事件更新日期，日历里该联系人每年仍只有一条生日。
3. 删除生日 → 事件从客户端消失。
4. `Highlights` 在所有客户端表现为只读（改色除外），尝试编辑事件被拒绝。
5. 冻结时钟下重复执行对账任务不产生任何同步事件。
6. 100 个联系人的重算在 2 秒内完成。
7. 翻到窗口内的未来年份能看到「N+k 岁」；翻到窗口外没有事件。

## 不做

农历生日、提前 N 天提醒（VALARM 仍可作后续注册表项，不作为验收）、
Web UI 展示（Phase 8/10）、把其它尚未设计的派生源塞进 Highlights
（只要求集合与 `generated_kind` 预留得下）。
