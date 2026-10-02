# 07 · 搜索、导出、Widget

状态：已完成

范围：**中**（REST「一律覆盖后」剩下的读表面；CalDAV 合成已在 05）。本批 3 条。

主要文件：`src/meridian/domain/search/repository.py`、`src/meridian/api/v1/search.py`、`src/meridian/domain/imex/service.py`、`src/meridian/api/v1/imex.py`、`src/meridian/api/v1/widget.py`、`src/meridian/domain/widget/`（若 today 组装不在 api 里）。

不要顺手改：[05](05-caldav-synthetic.md) 的 DAV sync、[08](08-calendar-ui.md) 的 `CalendarEventBar`、widget 鉴权 / `widget_tokens` 列、通讯录导出。

## 怎么做

**04 与 05 都完成后再开本批。** 搜索 / 导出 / Widget 文件不重叠，**可 3 路并行**（同一消息最多 4 路）。导出必须调用 05 已有的合成 ICS，不要第三套拼装。

1. （可并行，文件：`domain/search/**`）搜索命中只读日历时叠 overlay 字段；hide 仍可命中但带标记。
2. （可并行，文件：`domain/imex/service.py`）`export_calendar` 对只读集合导出合成 ICS（含 add、补丁；hide 的处理与 05 合成策略一致）。
3. （可并行，文件：widget today 组装）确认 `GET /api/v1/widget/today` 走已 apply 的 list；无 per-token 开关。
4. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。创建后必须等齐。不要同时改 `EventService.list_occurrences` 签名。

做完跑：搜索集成测一条 overlay 改标题能搜到新标题、旧标题按产品（建议：只索引合成后字段）；导出 fixture 与 DAV GET 同一 UID 字节策略一致；widget today 含 overlay 新增/隐藏标记。子代理不要 commit。

---

## 搜索走合成字段

- **目标：** `GET /search` 与 MCP `search` 对只读日历看到覆盖后的 SUMMARY/时间/完成态，而不是原文。
- **位置：** `domain/search/repository.py`（今天读 `calendar_index` / occurrences，**不会**自动吃 04 的 list apply）。
- **思路：** 查询后对命中行跑 `OverlayService.apply`，或搜索前用合成摘要。不要把 overlay 权威写进 `calendar_index`（reindex 会丢）。hide 条目不要从搜索里物理删除，除非 01 文档另有句；默认带标记返回。不要改搜索 kind 插件登记。

---

## 导出 ICS 用同一套合成器

- **目标：** 用户从 Web 导出一本只读日历时，得到的 ICS 与该用户默认（覆盖后）CalDAV GET 一致，而不是拼接 `raw_data`。
- **位置：** `ImportExportService.export_calendar`（今天 `list_live` + `raw_data.encode()`）。
- **思路：** 只读集合改为 OverlayService 合成后的 VCALENDAR；local 集合保持原文拼接。addressbook 导出不动。不要推 `sync_seq`。

---

## Widget today 覆盖后

- **目标：** 会话看板和 `wdg_` token 看板都显示覆盖后（token 本轮无 `show_original`）。
- **位置：** widget today 组装（`api/v1/widget.py` 及 domain）。`frontend` 样式放 08/09，本批只保证 JSON 已合成。
- **思路：** 若 today 已调 `list_occurrences` 默认 apply，本条以测试钉死即可，不要复制一套 overlay 逻辑。不要让 widget token 读 admin raw。
