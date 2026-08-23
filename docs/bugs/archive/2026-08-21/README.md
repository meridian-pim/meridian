# 用户侧 Web UI 缺陷批次

2026-08-21 对 `/app`（含登录 / 初始设置）做的体验审计。不含 `/admin`、`/widget`。
对照设计见 [11-ui-design.md](../11-ui-design.md)。

编号就是推荐修复顺序：**范围大的批次条数少，小问题多条捆在一起**。
一次只做一批，做完再开下一批，避免共享组件（命令面板、新建菜单、`RefreshingFrame`、详情面板、`SmartTextInput`）被并行改乱。

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-search-command-palette.md) | 大 | 2 | 搜索入口是假的 |
| [02](02-create-menu-url.md) | 中 | 2 | 新建冲掉当前上下文、桌面双菜单 |
| [03](03-overview-search-chips.md) | 小 | 5 | 「今日」看不到逾期；搜索芯片点反 |
| [04](04-tasks-pagination-complete.md) | 大 | 3 | 待办「今天」假空、完成像删除 |
| [05](05-calendar-allday-reminder.md) | 中 | 3 | 全天多一天、提醒空保存、全天开关清空 |
| [06](06-contacts-duplicate-create.md) | 小 | 4 | 联系人会静默复制 |
| [07](07-refreshing-frame.md) | 大 | 3 | 后台刷新把界面冻住 |
| [08](08-responsive-detail-panel.md) | 大 | 4 | 分屏切换丢草稿、Esc 关不掉 |
| [09](09-smart-text-tag-input.md) | 中 | 4 | 标签补全关不掉、选了去不掉 |
| [10](10-calendar-draft-timezone.md) | 大 | 4 | 编辑被刷新盖掉、时区两套账 |
| [11](11-calendar-quick-create.md) | 小 | 8 | 快捷创建看错时段、连点建两条 |
| [12](12-tasks-edit-and-quickadd.md) | 中 | 8 | 快速添加文案撒谎、编辑草稿被 Esc 吞 |
| [13](13-contacts-list-and-form.md) | 中 | 8 | 生日跳错年、筛选闪骨架、更多信息被藏 |
| [14](14-shell-layout-chrome.md) | 小 | 10 | FAB 挡按钮、主题图标、滚动、时区预设 |
| [15](15-calendar-remaining.md) | 小 | 其余日历 | 只读、空状态、工具栏、深链日期 |
| [16](16-tasks-remaining.md) | 小 | 其余待办 | 逾期开关、行样式、重复实例 due |
| [17](17-contacts-remaining.md) | 小 | 其余联系人 | 头像缓存、字母索引、类型下拉 |
| [18](18-by-design.md) | — | 不修 | 审计里看起来像 bug、设计文档已规定的行为 |

每条写：现象、位置、修复思路。思路只到「改哪、按哪条设计」，不写补丁。
