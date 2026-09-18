# 05 · CalDAV 合成视图与写入

状态：已完成

范围：**大**（协议字节、特权、sync-token；做错会让 Apple 把镜像写坏或永远重拉）。本批 2 条。

主要文件：`src/meridian/dav/caldav/resource.py`、`report.py`、`query.py`、`calendar_data.py`、`sync.py`、`src/meridian/dav/webdav/props.py`、`src/meridian/dav/deps.py`（读 03 已挂的 credential）、`src/meridian/domain/overlay/`（合成 ICS，02 已留 `apply_component`）。

不要顺手改：[04](04-rest-read-write.md) 的 REST schema、[06](06-mcp-overlay-tools.md)、`ResourceService.put` 的幂等/历史、`sync/engine.py` 外部拉取。不要给原文视图凭据加 `write-content`。

## 怎么做

**须串行：先 GET/REPORT/sync/特权（只读合成），再 PUT/DELETE 解释成 overlay。** 完成第 1 步前不要让客户端以为可写。

1. （须串行）按 `request.state` 上的 DAV credential `show_original` 分支：false → `calendar-data` 用合成 ICS、ETag 用 overlay 版本、`sync-collection` token 含 overlay 代数；true → 维持今天的 `raw_data`。`list_occurrences` 对覆盖后视图走 04 的默认 apply，原文视图传 `apply_overlay=False`。
2. （须串行，等第 1 步）覆盖后视图的 PUT/DELETE 调 OverlayService，**禁止** `ResourceService.put` 进 external/generated。解析客户端 ICS，相对当前原文 diff 成 add/patch/hide。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `formats/ical/merge.py` 当合成器。

做完跑：`tests/dav/test_acceptance.py` 增补两条凭据对照（同一资源原文 GET ≠ 覆盖后 GET）；PUT 覆盖后 `dav_resources.raw_data` 与 `sync_seq` 不变；原文凭据 PUT 仍 403；sync-token：只改 overlay 时原文凭据 token 不变、覆盖后凭据 token 变。子代理不要 commit。

---

## 合成 GET / REPORT / sync-token / 特权

- **目标：** `show_original=false` 的应用密码在 **同一本** 只读日历 URL 上看到覆盖后的事件（含 add、改过的字段、隐藏实例按产品：仍在展开结果里可用 `STATUS`/参数表达淡显，或 CalDAV 里隐藏=该实例不出现在 expand——**Web 要浅色所以 REST 仍返回 hide；CalDAV expand 对 hide 的实例不要发给客户端当普通忙碌块，可用 CANCELLED 仅出现在合成视图，不得写回 raw**）。实现时选一种不污染原文的表示，并在测试里钉死。
- **位置：** `calendar_data.render_calendar_data`、`query.find_matching_resources`、`handle_sync_collection`、`_privilege_names`。合成函数优先放 OverlayService，DAV 层只选视图。
- **思路：**
  - 0001 例外只发生在 **响应字节**；存储仍是 raw_data。
  - 合成 ETag = 原文 etag 与 overlay_rev 的组合；If-Match 用合成值。
  - 覆盖后 sync-token：**不要** `SyncJournalService.append` 打原集合。例如对外 token 编码 `sync_seq` + 该 collection 的 overlay 代数；原文凭据仍然只看 `sync_seq`。
  - 特权：覆盖后凭据对 external/generated 报写内容（否则 Apple 不会 PUT）；原文凭据保持今天的 `read`（generated 仍可 `write-properties` 改颜色，与 overlay 无关）。
  - Compat 与 Full 同一存储；覆盖后视图两边都合成，不要走 Compat merge 写回。

---

## PUT / DELETE 当作覆盖层

- **目标：** 覆盖后视图里，客户端以为这本日历可写；服务器把写入变成 sidecar，镜像不被下一轮 sync 盖掉用户的补丁。
- **位置：** `dav/caldav/resource.py` `put_resource` / DELETE。在 `ResourceService.put` **之前** 按集合 source_type + credential 旗标分支。
- **思路：**
  - UID 已在原文 → diff 当前原文 parse 结果与 PUT 体 → `patch` / `hide`（EXDATE、删组件、CANCELLED 视作 hide 窗口）。
  - UID 不在原文 → `add`。
  - DELETE 整资源 → hide 整条系列（`scope=all`），不是 `soft_delete` 原文。
  - 原文视图 PUT/DELETE 继续 403 `ReadOnlyCollectionError`。
  - 不要让 overlay 写入推高原 `sync_seq`、不要写 `resource_versions`。
  - 与 04 共用 OverlayService 原语，不要在 DAV 层另写一套补丁格式。
