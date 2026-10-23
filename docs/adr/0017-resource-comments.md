# 0017 · 资源评论作为独立 sidecar

- 状态：已采纳
- 日期：2026-10-23

## 背景

GitLab #33 要求用户能在事件、待办、联系人详情中添加多条按时间展示的富文本评论，并可编辑或删除。评论可由 WebUI、REST API、MCP 访问，但不要求 CalDAV / CardDAV 客户端可见。

事件描述和待办描述存于 iCalendar `DESCRIPTION`，联系人备注存于 vCard `NOTE`（[ADR 0015](0015-markdown-details.md)）。这些是单字段协议正文，不能承载多条独立评论。只读日历的 overlay-add 项没有 `dav_resources` 行，但同样是用户可见的事件或待办目标。

## 决策

1. **评论使用独立 sidecar 实体。** 使用评论专属表，不写入 `raw_data`、`calendar_index`、`contact_index`、`resource_versions`、DAV 导出或 CalDAV `sync_seq`。它遵循 [ADR 0012](0012-sidecar-webui-domains.md)；不会改变 [ADR 0015](0015-markdown-details.md) 对 `DESCRIPTION` / `NOTE` 的既有契约。

2. **目标关联采用互斥的资源 ID / overlay ID。** 普通事件、待办和联系人评论关联 `dav_resources.id`；只读日历的 overlay-add 评论关联对应 `calendar_overlays.id`。一条评论只能有一种目标关联。领域服务须检查目标归属当前用户、目标类型为 VEVENT / VTODO / VCARD，且 overlay 目标确为 `kind=add`。不能依赖 overlay 缓存的 `resource_id`，也不能把评论挂到 `patch` / `hide` 行。

3. **评论是单用户的时间序列。** 第一版只有一个用户，不存作者身份。按 `created_at` 升序展示，同一时间按评论 ID 升序稳定排序；编辑只更新正文与 `updated_at`，保留 `created_at`。不另做编辑历史或软删除。

4. **资源范围按逻辑对象确定。** 重复事件的所有 occurrence 共用其底层系列资源的评论。待办与联系人评论关联各自资源。overlay-add 项按其 `calendar_overlays.id` 关联，不因 UID 或 occurrence 展开而复制评论。

5. **评论正文保存 Markdown 源码字符串。** REST API 与 MCP 收发源码；WebUI 复用 `MarkdownEditor` / `MarkdownBody`，沿用 [ADR 0015](0015-markdown-details.md) 的 GFM 子集与 HTML 消毒要求。不保存编辑器 JSON 或预渲染 HTML，不另引入富文本依赖。

6. **评论通过现有应用入口访问。** WebUI 详情、REST API 和 MCP 提供列表、新增、编辑、删除。评论不进入 CalDAV / CardDAV，不加入资源全文搜索、历史版本或 DAV 字段。

7. **生命周期跟随目标。** 资源软删除后评论随资源保留，恢复后仍可见；资源物理删除时通过外键级联删除其评论。overlay-add 清除或所属集合删除时，评论随 overlay 行级联删除。删除单条评论为物理删除。

## 否决的方案

**A. 把多条评论序列化进 `DESCRIPTION` / `NOTE`**

这会破坏字段语义，也会让原字段编辑覆盖评论集合；协议客户端还会误把评论当描述或备注。否决。

**B. 只用 `dav_resources.id` 作为评论目标**

overlay-add 没有 `dav_resources` 行，无法以此关联。将 overlay 的缓存 `resource_id` 当作 UID 身份也不稳定。否决。

**C. 仅用 UID 字符串关联所有目标**

UID 需要结合 collection、组件类型和资源生命周期才能消歧，且联系人资源使用的对象语义不同。外键也无法保护目标清理。否决。

**D. 每个 occurrence 单独保存评论**

重复实例是同一个系列资源的展开视图，按 occurrence 拆分会让系列级详情产生多份评论集合。否决。

**E. 通用 EAV 或复用 `time_records` / `calendar_overlays` 承载评论正文**

评论有独立 CRUD 和生命周期，应该使用类型化的专用实体；覆盖层继续只表达日历覆盖。否决。

## 后果

**好的：**

- 评论正文、现有协议描述/备注及 overlay 的职责边界清楚；不改资源 ETag、历史版本或 CalDAV 同步序号。
- 外键可随资源与 overlay 清理评论；目标校验集中在领域服务。
- WebUI、REST 和 MCP 共用一套 Markdown 源码与领域操作。

**代价：**

- 评论目标需要在资源 ID 与 overlay ID 两种关联间校验互斥；目标所有权和组件类型不能只靠外键表达。
- 资源进入回收站期间评论仍留在数据库；overlay-add 清除则评论立即删除。
- DAV 客户端看不到评论；搜索、评论编辑历史和作者信息不在第一版范围内。
