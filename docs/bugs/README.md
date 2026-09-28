# 用户侧缺陷批次（2026-09-27 · GitLab #31 #32 #34 #41）

上一轮 01–02（GitLab #28–#29）已修完，在 [archive/2026-09-27](archive/2026-09-27/)。更早：[archive/2026-09-19](archive/2026-09-19/)、[archive/2026-09-18](archive/2026-09-18/)、[archive/2026-08-24](archive/2026-08-24/)、[archive/2026-08-21](archive/2026-08-21/)。

本目录来自 GitLab issues #31 #32 #34 #41（`glab issue view`）。编号就是推荐修复顺序。执行也走新分支，合入 MR 时引用本计划；issue 等代码落地后再关。

对照：[11-ui-design.md](../11-ui-design.md)、归档 [01-search-command-palette.md](archive/2026-08-21/01-search-command-palette.md)、[12-search.md](archive/2026-08-24/12-search.md)、[03-calendar-event-bar.md](archive/2026-08-24/03-calendar-event-bar.md)、[adr/0014-readonly-calendar-overlay.md](../adr/0014-readonly-calendar-overlay.md)。

## 怎么修（每批都遵守）

一次只做一批。做完再开下一批。

- 子代理 `model`：**`cursor-grok-4.6-xhigh`**
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小问题多条捆在一起。复杂项一批只修一两个。

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-global-search-results.md) | 中 | 1 | 全局搜索有结果却不显示；Command 过滤只 watch search |
| [02](02-readonly-event-lock-icon.md) | 小 | 1 | 只读锁图标沉底；只动事件条模板 |
| [03](03-advanced-search-filters.md) | 中 | 1 | 高级搜索筛选被工具栏锁高；要分组拓宽 |
| [04](04-overlay-second-edit-500.md) | 中 | 1 | 二次编辑已有 overlay 的只读项 HTTP 500 |

每条写：现象、位置、修复思路。思路只到「改哪」，不写补丁。

## 并行安排

| 轮次 | 可同时做的批次 | 为什么可以同时 |
|---|---|---|
| 第 1 轮 | 01 + 02 | Command UI 与 `CalendarEventBar` 文件不重叠 |
| 第 2 轮 | 03 | 高级搜索 `SearchView` / `SearchFilters`，与 01 边界已划清 |
| 第 3 轮 | 04 | overlay 写路径 / 后端，与前三批不抢 |

默认仍一次只做一批。01 与 02 若加速可同一轮；03 不要与 01 同时改 `SearchView`（01 应只动 Command 层）。04 单独做。

你说「修 N」或丢一个文件路径进来即可。

## 原句落在哪一批

| 原句 | 批 | 来源 |
|---|---|---|
| 全局搜索搜索出结果后不能正常显示，删除一个字后才会显示一瞬间 | 01 | GitLab #32 |
| 只读日程在日历视图上的小图标应显示在标题之前或干脆不显示，不应显示在最下方 | 02 | GitLab #34 |
| 高级搜索页上方筛选功能显示不下时不会自己拓宽而是只有一行+上下滚动条；改成自动拓宽并给筛选项分类 | 03 | GitLab #31 |
| 二次编辑一个有覆盖层的只读项目时报错：请求失败 http500 | 04 | GitLab #41 |
