# 0014 · 只读日历覆盖层

> 后续调整：日历的月、周、日和列表视图不再淡显覆盖层隐藏的事件和待办，而是完全过滤；恢复入口见当前界面规范。本文保留当时的设计决策。

- 状态：已采纳
- 日期：2026-09-18

## 背景

`source_type != local` 的日历（外部镜像、Highlights、插件只读集）对用户只读；
原文改动的唯一出路是「复制到我的日历」，新 UID、与来源解耦。GitLab #22 要求
在**不污染镜像**的前提下，对只读日历做增 / 藏 / 改（含重复实例窗口），并让
CalDAV / MCP 令牌可选「原文」或「覆盖后」视图。

本条补充 [0001](0001-raw-data-as-source-of-truth.md)、[0002](0002-collection-scoped-sync-seq.md)、
[0008](0008-mcp-token-auth.md)、[0009](0009-mcp-tool-conventions.md)、
[0012](0012-sidecar-webui-domains.md)，不推翻：互操作原文仍只有一份 `raw_data`；
sidecar 仍不进 `resource_versions`、不推高原集合 `sync_seq`。

## 决策

1. **覆盖层是 sidecar 表，不是第二份 `raw_data`。**
   表名 `calendar_overlays`。键是 `user_id` + `collection_id` + `uid`，加上重复窗口
   （`recurrence_id` 和/或 `this_and_future` 起点）。`resource_id` 可作缓存，generated
   硬删会换 id，**不能**当唯一键。跨同步认 `uid`。
   写入走 `OverlayService` 与现有 REST `/api/v1/events` `/tasks`（只读目标上的写 =
   overlay），**禁止** `ResourceService.put` 进 external / generated 的用户通道。

2. **不写只读集合的 `raw_data`。**
   覆盖层不进 `resource_versions`，不追加原集合 `collection_changes`，不推高该集合
   `sync_seq`。外部同步仍整份覆盖镜像；叠补丁发生在读路径。

3. **作用范围是全部只读源。**
   `external` 与 `generated` 同一套。`source_type != local` 仍是原文只读的唯一判定，
   **不**加 `is_readonly` 列。

4. **字段补丁，overlay 赢。**
   只存改过的字段。原文以后更新时，补丁字段仍用 overlay 值，未改字段跟原文。
   隐藏是独立 `kind=hide`，不是往原文写 `EXDATE` / `STATUS:CANCELLED`。
   新增是 `kind=add`：自己的 UID，挂在原只读 `collection_id` 上，不插入 `dav_resources`。

5. **重复窗口只在覆盖层生效。**
   复用 `this` / `this_and_future` / `all`。禁止往原文写 EXDATE，禁止 `split_this_and_future`
   拆只读 UID。`this_and_future` 存起点，apply 时对窗口内实例生效。

6. **CalDAV：按凭据选择视图（对 0001 的按凭据例外）。**
   `dav_credentials.show_original` 默认 `false`（覆盖后）：
   - **同一 URL** 的 GET / REPORT 返回合成 ICS（`raw_data` + overlay），不得把合成结果写回存储；
   - PUT / DELETE 解释为覆盖层；`current-user-privilege-set` 对该凭据报写内容；
   - 合成 ETag 与 sync-token 随 overlay 变。对外 sync-token 编码原 `sync_seq` **加**
     该集合 overlay 代数；**不得**让原文视图客户端因 overlay 变化而重拉。
   `show_original=true`：字节必须来自 `raw_data`（0001 原文），特权仍只读，PUT/DELETE 403。

7. **REST 会话始终覆盖后，始终能改覆盖层。**
   搜索、导出 ICS、会话 Widget、widget token 看板同一规则。管理端看资源
   `raw_data` **永远原文**。widget token 本轮不加 `show_original`。

8. **MCP 仍是单一 `/mcp`。**
   主工具按 `mcp_tokens.show_original` 合成。额外 `overlay_*` 仅当
   `show_original=false` **且** `mcp.overlay_tools_enabled`（默认 true）时出现在
   `tools/list`。overlay 写入算写工具，受 `mcp.write_enabled` 约束。不新开 HTTP 路径，
   不改一等 26 个工具名。

9. **Web UI：只读源仍用斜纹+锁标识「源只读」；编辑/删除/完成/拖时间走覆盖层。**
   「复制到我的日历」保留（新 UID、切断联系）。有覆盖的事件另有标记；覆盖隐藏浅色仍显示，
   不用 ICS `CANCELLED` 删除线冒充。

10. **未来自动化（本轮不实现引擎）。**
    默认看覆盖后，规则可 `ignore_overlay`。覆盖层**新增**事件的日历身份是原只读
    `collection_id`。写后 HOOK 形状预留该 id。

## 否决的方案

**A. 把覆盖写进只读集合的 `raw_data`（EXDATE / RECURRENCE-ID / X-MERIDIAN-*）**
下一轮外部同步或 Highlights 对账会盖掉；会推高 `sync_seq`、污染镜像。否决。

**B. 另开一本 local 影子日历给覆盖后事件**
会进 `calendar-home-set`，DAV 看见两本；同 UID 双份。否决。

**C. 给 collection 加 `is_readonly`**
与 `source_type` 双源。否决。

**D. 通用 EAV / `resource_extra`**
0012 已否决。否决。

**E. 用「复制到我的日历」冒充覆盖层**
copy 是切断联系；overlay 仍绑原文 UID。两条路径并列。否决（作为替代）。

**F. 第二套 `/mcp` HTTP 或 REST Bearer**
0008 / 0009：MCP 单一端点；REST 用会话。否决。

**G. DAV 永远原文、令牌开关只做在 MCP**
#22 明确 CalDAV 令牌可选视图。否决。

## 后果

**好的：**

- 镜像与 Highlights 对账仍只碰 `raw_data`；用户补丁活在 sidecar。
- Apple / Thunderbird 用默认应用密码能看见并改「覆盖后的学校课表」，而不把改动写回远端。
- Web / REST / 默认 MCP 行为一致。

**代价：**

- 0001 对「覆盖后」DAV 凭据不再「字节 ≡ 存储」；必须靠测试钉死合成结果不写回。
- 两套 ETag / sync-token（原文 vs 覆盖后），实现复杂。
- CalDAV 无法「浅色显示」隐藏实例：REST/Web 返回 hide 标记并浅色显示；
  CalDAV `show_original=false` 的覆盖后视图对 hide **从 expand / 成员列表省略**
  （整 UID `scope=all` 时 PROPFIND/GET 视同不存在）；**不得**用合成
  `STATUS:CANCELLED` 冒充仍发给客户端，更不得写回 `raw_data`。
  `show_original=true` 仍只看 `raw_data`，不受 overlay hide 影响。
- sidecar 不进 `resource_versions`；覆盖层历史若以后要做，另开表。
