# 0012 · sidecar 领域承载 WebUI 专属功能

- 状态：已采纳
- 日期：2026-08-22

## 背景

[0001](0001-raw-data-as-source-of-truth.md) 规定 `raw_data` 是日历 / 联系人的唯一权威。
Web UI 要加 CalDAV 表达不了的能力（时间追踪、插件、课表同步）。
这些字段若进 `raw_data`，每次微调都重写整份 ICS、推高 `sync_seq`、让全体客户端重拉；
若进投影表，`meridian reindex` 会静默丢掉。

本条补充 0001，不推翻：`raw_data` 只管辖「外部 CalDAV / CardDAV 客户端需要看见或保留」的数据。

## 决策

1. **CalDAV 是协议适配器，不是数据模型。**
   REST / MCP / Web UI 与 DAV 平级，不是它的派生物。

2. **新的高级功能 = 新的 sidecar 领域。**
   自己的表 + 自己的 `/api/v1`；需要出现在日历上时，可另写
   `source_type='generated'` 只读 VEVENT（Highlights 模式，见 [0005](0005-highlights-yearly-events.md)）。
   链到核心：FK `dav_resources.id`；跨源重同步后仍要认的，用 `uid`。

3. **新字段判据：**「外部 CalDAV 客户端要看见或保留它吗？」
   - 否（WebUI 专属的常态）→ sidecar 表，不动 `raw_data`。
   - 是 → 才写 `X-MERIDIAN-*` 进 blob，并承担写入管线代价。

4. **高频可变数据不走 `ResourceService.put`。**
   该路径重序列化 ICS、重建 occurrence、追加整份 `resource_versions`、
   推高 `sync_seq` 并写 `collection_changes`。交互频率的数据（拖时间记录边）不可接受。

5. **sidecar 不进 `resource_versions`、不推高 `sync_seq`、不进 `.ics` / `.vcf` 导出。**
   完整备份是数据库 dump，不是 DAV 导出。
   权威数据也不进投影表（[0001](0001-raw-data-as-source-of-truth.md)），必须有自己的表。

6. **不要通用 EAV 表。**
   每个功能用自己表上的类型化列。第三方插件字段等插件真出现时再建
   `resource_plugin_data(resource_id, plugin_id, data jsonb)`，现在不建。

## 否决的方案

**A. 所有 WebUI 字段写进 `raw_data`（`X-MERIDIAN-*`）**
外部客户端不需要，却要为每次微调付完整写入与全员重同步的成本。否决。

**B. 权威数据放进投影表**
`reindex` 会静默丢掉。否决。

**C. 一张通用 EAV / `resource_extra` 键值表**
查询、约束、迁移都变糊。否决。

**D. 改 0001，让 sidecar 与 `raw_data` 并列成为日历权威**
互操作数据仍只能有一份权威。否决。

## 后果

**好的：**

- 0001 不变量不变：客户端不认识的协议字段仍然不会丢。
- WebUI 专属功能按自己的频率写自己的表，不骚扰 CalDAV 客户端。

**代价：**

- 日历可见性若需要，要维护 generated VEVENT 投影，对账跟 Highlights 一样。
- sidecar 的历史与导出不走 DAV；完整备份必须 dump 数据库。
- 「所有写入都走 `ResourceService`」只适用于互操作资源。
