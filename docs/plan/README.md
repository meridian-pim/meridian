# 开发计划

每个阶段一份文档，结构统一：

```text
目标        这个阶段结束时系统能做什么
前置        依赖哪些阶段的产出
任务        可勾选的步骤，按实现顺序排列
交付物      新增/变更的文件与模块
验收标准    可客观验证的条件，全部满足才算完成
不做        本阶段明确推迟的内容
```

任务清单里的 `- [ ]` 直接勾选，不要事后重写。阶段完成后更新
[`../08-roadmap.md`](../08-roadmap.md) 的状态表。

进行中的功能批次（与上表阶段计划分开）：

- [插件支持](plugin-support/)（GitLab #17）
- [插件宿主通用能力](plugin-sdk-gaps/)（待办门面、外部标识、集合设置、凭据、调度间隔）
- [只读日历覆盖层](readonly-calendar-overlay/)（GitLab #22）
- [富文本详情](rich-text-details/)（GitLab #24）
- [后台错误日志与任务详情](admin-logs-and-tasks/)（错误日志入库、任务筛选/详情）
- [日历 / 今日 / 侧栏 UX](calendar-ux/)（GitLab #35 #37 #38 #39）
- [资源评论](resource-comments/)（GitLab #33）

| 阶段 | 文档 |
|---|---|
| Phase 0 | [架构与数据模型](phase-00-foundation.md) |
| Phase 1 | [WebDAV + CalDAV Core](phase-01-caldav-core.md) |
| Phase 2 | [CalDAV 完整同步能力](phase-02-caldav-sync.md) |
| Phase 3 | [CardDAV](phase-03-carddav.md) |
| Phase 4A | [配置注册表](phase-04a-settings-registry.md) |
| Phase 4B | [Highlights 派生日历](phase-04b-highlights.md) |
| Phase 4C | [统一任务平台](phase-04c-jobs-platform.md) |
| Phase 5 | [REST + Search](phase-05-rest-search.md) |
| Phase 6 | [External CalDAV Sync](phase-06-external-sync.md) |
| Phase 7 | [MCP](phase-07-mcp.md) |
| Phase 8 | [用户 Web UI](phase-08-user-web-ui.md) |
| Phase 9 | [管理 Web UI](phase-09-admin-web-ui.md) |
| Phase 10 | [Widget](phase-10-widget.md) |
| Phase 11 | [兼容性测试与发布](phase-11-compatibility.md) |
