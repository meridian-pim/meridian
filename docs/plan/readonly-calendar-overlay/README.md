# 只读日历覆盖层（GitLab #22）

只读日历（`source_type != local`）原文仍只读；用户用 **sidecar 覆盖层** 增 / 藏 / 改事件与待办。Web、REST、默认 CalDAV/MCP 令牌看见覆盖后的视图；选「显示原文」的令牌看见 `raw_data`。

对照：[GitLab #22](https://code.everpast.cn/hexianglong/Meridian/-/work_items/22)、[ADR 0001](../../adr/0001-raw-data-as-source-of-truth.md)、[0002](../../adr/0002-collection-scoped-sync-seq.md)、[0008](../../adr/0008-mcp-token-auth.md)、[0009](../../adr/0009-mcp-tool-conventions.md)、[0012](../../adr/0012-sidecar-webui-domains.md)、[00-product](../../00-product.md) §二十、[03-data-model](../../03-data-model.md)、[04-url-namespace](../../04-url-namespace.md)、[09-settings](../../09-settings.md)、[11-ui-design](../../11-ui-design.md) §3.4 / §9.5 / §15。本轮新 ADR 在 [01](01-adr-and-contracts.md)。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理 `model`：**`cursor-grok-4.6-xhigh`**
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-adr-and-contracts.md) | 大 | 2 | 先把 0001 例外、sidecar、令牌视图写死，后面实现才不会各写一套 |
| [02](02-overlay-store.md) | 大 | 2 | 覆盖层表和 apply / field-wins / 重复窗口，所有读写真身 |
| [03](03-token-flags.md) | 中 | 2 | CalDAV/MCP 令牌 `show_original` + 额外工具开关；05/06 的身份 |
| [04](04-rest-read-write.md) | 大 | 2 | REST 一律覆盖后；现有 CRUD/完成改只读集合 = 写覆盖层 |
| [05](05-caldav-synthetic.md) | 大 | 2 | 同一本日历合成 ICS；PUT/DELETE 当覆盖层；sync-token 不污染原文 |
| [06](06-mcp-overlay-tools.md) | 中 | 2 | 主工具按令牌合成；`overlay_*` 仅覆盖后视图暴露 |
| [07](07-search-export-widget.md) | 中 | 3 | 搜索 / 导出 ICS / Widget 与 REST 同一套覆盖后 |
| [08](08-calendar-ui.md) | 大 | 2 | 日历自然编辑 + 覆盖/隐藏样式 |
| [09](09-tasks-ui.md) | 中 | 2 | 只读待办勾选完成与编辑走覆盖层 |

默认一次只做一批。文件不重叠时：

- **01 完成后** 做 02（须串行；02 的表形状以 01 为准）。
- **02 完成后**：03 与 04 **可同一轮**（迁移序号：02 = 下一号 overlay 表，03 = 再下一号令牌列；不要两批抢同一张 Alembic）。
- **03 + 04 完成后**：05 与 06 **可同一轮**（`dav/` vs `mcp/`；都只调用 02 的 OverlayService 和 04 已接线的 `list_occurrences`）。
- **04 完成后** 即可做 08 与 09 **可同一轮**（不必等 05–07）。不要与 04 同时改 `schema.d.ts` / `api/events.ts`。
- **07** 等 04（搜索、Widget）和 05（导出复用合成 ICS）。可与 08/09 同一轮，但不要和 05 同时改 `domain/imex/service.py`。

没写「并行」的项，执行时当串行或主会话做。

## 需求 / 决策落在哪一批

| 原句 / 决策 | 批 |
|---|---|
| GitLab #22 只读日历覆盖层 | 全部 |
| 只读日历原文只读；增/藏/改走覆盖层 | 02、04、05 |
| 覆盖一次或多次（可重复） | 02、08、09 |
| 覆盖范围复用「仅此次 / 此次及以后 / 全部」；不拆原文 UID | 02 |
| 新增事件的未来自动化按原只读日历跑 | 01 文档预留、04 钩子形状 |
| CalDAV/MCP 令牌可配是否显示覆盖前原文；默认否（覆盖后） | 03 |
| 令牌创建时或之后可改该开关 | 03 |
| CalDAV 同一本日历 GET/REPORT 返回覆盖后 ICS，PUT/DELETE 当覆盖层 | 05 |
| MCP 覆盖后视图才暴露 `overlay_*`（原文/状态/改覆盖层）；仍走单一 `/mcp` | 06 |
| 额外 overlay 工具开关，默认开 | 03、06 |
| REST 始终覆盖后且始终能改覆盖层 | 04 |
| 搜索、导出 ICS、会话 Widget、widget token 都覆盖后 | 07 |
| 管理端看 `raw_data` 永远原文 | 01、04（不改 admin resource GET） |
| 有覆盖的事件特殊样式；覆盖删除浅色仍显示 | 08、09 |
| 待办可通过覆盖层标记完成 | 04、09 |
| 原文更新后，覆盖层改过的字段仍赢 | 02 |
| 覆盖层作用于全部只读源（external + generated） | 01、02 |
| 只读事件的编辑/删除/完成/拖时间 = 写覆盖层；「复制到我的日历」保留 | 08、09 |
| 后续自动化可配无视覆盖层（默认否） | 01 只留句，本轮不建引擎 |

## 本轮明确不做

- GitLab #23 自动化引擎；只在文档和写后 HOOK 形状上预留 `collection_id` / 未来的 `ignore_overlay`。
- 把覆盖层写进只读集合的 `raw_data`，或推高该集合的 `sync_seq`。
- `is_readonly` 列、第四种 `source_type`、通用 EAV。
- 第二套 `/mcp` HTTP、REST Bearer、把 overlay 配进全局 `app_settings` 当 per-token 旗标。
- widget token 独立「原文 vs 覆盖后」开关。
- 用「复制到我的日历」冒充覆盖层（copy 仍是新 UID、切断联系）。
- 反向写入远端 CalDAV / 外部源。
- 重写已采纳 ADR 正文；只新增 0014 并改旧条状态为「被 0014 补充」。
- 重写 `docs/plan/phase-*.md` 阶段表。
- 顺手补 `docs/03-data-model.md` 里 `time_records` / `mcp_tokens` 等文档债。
