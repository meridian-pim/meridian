# 01 · ADR 与产品契约

状态：已完成

范围：**大**（给 0001 开 DAV 合成例外，后续批次都挂在这几句话上）。本批 2 条。

主要文件：`docs/adr/0014-readonly-calendar-overlay.md`、`docs/adr/README.md`、`docs/00-product.md`、`docs/01-architecture.md`、`docs/03-data-model.md`、`docs/04-url-namespace.md`、`docs/05-core-mechanisms.md`、`docs/09-settings.md`、`docs/11-ui-design.md`。

不要顺手改：[02](02-overlay-store.md) 的表 DDL 实现、[03](03-token-flags.md) 的列与签发 UI、[05](05-caldav-synthetic.md) 的 DAV 代码、[08](08-calendar-ui.md) 的 Vue。已采纳 ADR **不改正文**。不要重写 `docs/plan/phase-*.md`。

## 怎么做

**须串行：先 ADR，再改产品/模型/URL/UI 文档。** 同决策文件不要并行改。

1. （须串行 / 主会话或一路子代理）写 ADR 0014，并把 0001 / 0009 / 0012 的索引状态改为「被 0014 补充」（0001 已是被 0012 补充，写成被 0012、0014 补充）。完成前不要改 `00-product` 里「一律只读」那几句，避免和 ADR 拧着。
2. （须串行，等第 1 步）按 ADR 改产品、数据模型、URL、设置计数、UI 反模式。只补覆盖层相关段。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `docs/03-data-model.md` 去补 `time_records` / widget token 文档债。

做完跑：无代码测试。主会话核对 ADR 编号与 `docs/adr/README.md` 表一致。子代理不要 commit。

---

## 写 ADR 0014：只读日历覆盖层

- **目标：** 三个月后不必争论「覆盖层存在哪、DAV 看不看得见、PUT 会不会污染镜像」。
- **位置：** `docs/adr/0014-readonly-calendar-overlay.md`；索引 `docs/adr/README.md`。补充 0001 / 0002 / 0008 / 0009 / 0012，不推翻 sidecar 原则。
- **思路：** 写清并否决备选。要点必须包含：
  - 覆盖层是 **sidecar 表**（自己的 `/api/v1` 与领域服务），FK 认 `collection_id` + `uid`（+ `recurrence_id` / 窗口）；`resource_id` 可作缓存但 generated 硬删会断，不能当唯一键。
  - **不写** 只读集合的 `raw_data`，不进 `resource_versions`，**不推高** 原集合 `sync_seq`。
  - 作用范围：所有 `source_type != local`（external 与 generated 同一套）。
  - 字段补丁：只存改过的字段；原文以后更新时 **overlay 字段赢**，未改字段跟原文。
  - 重复：`this` / `this_and_future` / `all` 只在覆盖层按窗口生效，**禁止**往原文写 EXDATE / 拆 UID。
  - CalDAV：`show_original=false`（默认）时，**同一 URL** 的 GET/REPORT 返回合成 ICS，PUT/DELETE 解释为覆盖层；`current-user-privilege-set` 对该凭据报写。`show_original=true` 时字节来自 `raw_data`、特权仍只读。这是对 0001「DAV 字节必须来自 raw_data」的 **按凭据例外**，合成结果不得写回存储。
  - 覆盖后视图的 ETag / sync-token 必须随 overlay 变，且 **不得** 让原文视图客户端误重拉；原文 token 仍只用 `sync_seq`。
  - REST 会话：**始终**覆盖后，始终能改覆盖层。管理端资源原文 GET 仍 `raw_data`。
  - MCP：主工具按令牌开关合成；额外 `overlay_*` 仅 `show_original=false` 且 `mcp.overlay_tools_enabled` 时暴露。不新开 `/mcp` 路径。
  - UI：只读集合上的编辑/删除/完成/拖时间 = 覆盖层；斜纹+锁仍表示「源只读」；「复制到我的日历」保留。
  - 未来自动化默认看覆盖后，可 `ignore_overlay`；覆盖层**新增**事件的日历身份是原只读 `collection_id`。本轮不实现引擎。
  - 否决：改 `raw_data`、侧车再开一本 DAV 日历、`is_readonly` 列、通用 EAV、用 copy 当 overlay、第二套 MCP HTTP。

---

## 改产品与 UI 契约

- **目标：** `00` / `01` / `03` / `04` / `05` / `09` / `11` 与 0014 同一套句子；实现批次只引用不另发明。
- **位置：**
  - `docs/00-product.md` §二十.5（复制不再是唯一出路）、成功标准「外部事件保持只读」改为「原文只读 + 覆盖层」；MCP 工具清单预留 `overlay_*`（细目 06 落地）。
  - `docs/01-architecture.md`：写管线仍对原文 `assert_writable`；覆盖层走新服务。`source_type` 仍是原文只读的唯一依据。DAV 硬约束改为「原文视图必须 raw_data；覆盖后视图见 0014」。
  - `docs/03-data-model.md`：新加覆盖层表组（名称以 02 为准，本批写意图与键）；`dav_credentials` / `mcp_tokens` 增加 `show_original`（默认 false）。**不要**给 collection 加 `is_readonly`。不要顺手补其它未写的表。
  - `docs/04-url-namespace.md`：REST 仍用现有 `/events` `/tasks`（只读集合上的写 = overlay）；MCP 仍单一 `/mcp`；不写第二 MCP 路径。
  - `docs/05-core-mechanisms.md`：覆盖层 vs ICS `RECURRENCE-ID`；ETag：原文 vs 合成视图两套。
  - `docs/09-settings.md`：新键 `mcp.overlay_tools_enabled`（bool，默认 true）；更新项数。
  - `docs/11-ui-design.md` §3.4 / §9.5 / §15：只读源仍斜纹+锁；**允许**覆盖层编辑入口；覆盖中事件另有标记；覆盖隐藏浅色仍显示（不要当成 CANCELLED 删除线）。
- **思路：** 只改覆盖层相关段落。`docs/plan/README.md` 已由本轮计划挂链，本批不必再动阶段表。
