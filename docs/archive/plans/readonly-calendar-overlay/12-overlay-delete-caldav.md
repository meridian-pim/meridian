# 12 · 只读删除不写回远端 / 不污染原文 CalDAV

状态：已完成

范围：**中**（核对 + 钉回归；仅在证实有泄漏时才改写路径）。本批 2 条。

主要文件：`src/meridian/domain/events/write.py`、`src/meridian/domain/tasks/write.py`、`src/meridian/dav/caldav/resource.py`、`src/meridian/dav/caldav/overlay.py`、`src/meridian/dav/caldav/calendar_data.py`、`src/meridian/domain/overlay/service.py`、`tests/integration/test_api_events.py`、`tests/dav/test_acceptance.py` / `tests/dav/test_highlights_dav.py`。

不要顺手改：[10](10-list-lock-and-edit-banner.md)、[11](11-detail-overlay-panel.md)、外部 sync 写回远端、覆盖层历史表。**本批要改** hide 的 CalDAV 表示：从合成 CANCELLED 改为省略。

## 怎么做

**须串行：先钉契约与测，再按需修。** 不要与 11 抢用户心智文档；可与 10 同轮（后端 vs 前端）。

1. （须串行）用集成/DAV 测钉死本批「决策解读」（见下条）。先跑现有 `test_readonly_delete_hides_in_list`、`test_delete_event_hides_via_overlay`、`test_overlay_view_put_does_not_touch_raw_or_sync_seq`。
2. （须串行，仅当测失败或发现泄漏）修写路径 / sync-token / 原文凭据分支；改完补回归。
3. 子代理不指定 `model`。

做完跑：上述 DAV + API 只读删除相关测。子代理不要 commit。

---

## 决策解读（本批按此实现）

用户确认（issue 评论「开始」补充）：**未配置 `show_original=true` 的 CalDAV 客户端不显示已删除项。**

1. **Web/REST 删只读 = overlay hide/clear**，不得 `ResourceService.delete/put`、不得改 `raw_data`、不得推高原集合 `sync_seq`。
2. **不得写回外部 CalDAV 源**（出站 DELETE/PUT 仍禁止）。
3. **`show_original=true` 的应用密码** 不得因 overlay hide 而看到删除/CANCELLED 或 token 抖动（仍看 `raw_data`）。
4. **`show_original=false`（默认覆盖后）**：**hide 的实例从 CalDAV expand/GET 合成结果中省略**，不要再用合成 `STATUS:CANCELLED` 冒充仍发给客户端。Web/REST 仍浅色显示 hide（ADR UI 不变）。同步补 ADR 0014 相关句。

---

## 钉死不写回、不污染原文视图

- **目标：** 回归测明确断言：只读 DELETE 后 `raw_data` 不变、原集合 `sync_seq` 不变、原文凭据 GET/REPORT 仍是原文；覆盖后凭据可按 ADR 见合成结果。
- **位置：** `EventWriteService._overlay_delete` / `_overlay_hide`、`TaskWriteService` 对称路径、`dav/caldav/overlay.delete_overlay`、`calendar_data` 合成注释与测。
- **思路：** 优先补/收紧测试。只有测失败才改代码。不要把 hide 改成写 `EXDATE`/`CANCELLED` 进 `raw_data`。不要顺手改 MCP。

---

## 若发现真实泄漏再修

- **目标：** 若原文凭据或 `sync_seq` 被 overlay 删除带动，收拢到 overlay 代数 / `show_original` 分支。
- **位置：** `dav/webdav/props.py` sync-token、`dav/caldav/sync.py`、`OverlayService` 头注释契约。
- **思路：** 对照 ADR 0014 §6 与批 05 已归档意图。修完必须有失败→通过的回归用例。无泄漏则本条标「已落地（仅验证）」即可。
