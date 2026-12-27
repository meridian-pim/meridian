# Meridian 开发规则

Meridian 是自托管的 CalDAV / CardDAV 个人信息管理服务。先核对 [README](README.md) 和[文档索引](docs/README.md)，再按任务查阅源码、接口和测试。

## 改动范围

- 后端入口为 [create_app](src/meridian/main.py)，业务代码在 `src/meridian/`。按需查看 `api/`、`dav/`、`domain/`、`db/`、`sync/`、`jobs/` 和 `plugins/`。新增子模块前先与用户确认并联系项目管理人员。
- 优先复用标准库和已有组件。涉及产品行为、兼容性、数据或权限的未决问题先核实，再请用户决定。范围外的优化只提出建议。
- Serena 可按需查 Python、TypeScript 和 Vue 符号。动态路由、插件注册和跨端调用要结合源码核实。变更共享数据时，检查受影响的接口、同步行为、权限和迁移。
- 功能与缺陷计划、执行及交付见[项目技能](.agents/README.md)。并行仅用于互不依赖的工作，最多四路，主会话整合与提交。

## 实现

- 后端用 uv，依赖以 `pyproject.toml` 和 `uv.lock` 为准。Python 导入先标准库和第三方，再本地模块，分组空行。组内 from 优先并按字母排序，同目录相对导入，跨目录绝对导入。
- 公开模块、类、函数写中文 docstring，保留有效注释和类型注解，复杂逻辑解释原因。泛型用 typing。类名 PascalCase，模块、函数和变量 snake_case，常量全大写。
- 组件使用独立日志标识，在系统边界、状态变更、异常和批处理进度处保留根因。日志避免暴露用户内容和凭据。公共接口或数据结构变化在注释或提交中说明兼容性及迁移办法。
- [前端](frontend/package.json) 使用 Vue 与 TypeScript，覆盖 app、admin 和 widget。优先复用已有组件和 shadcn-vue。沿用现有国际化方式，简体中文优先。常用操作和确认框提供快捷键与桌面提示，操作结果清晰可见，保留取消或撤销路径。

## 审查与交付

- 主程序的 Issue 在 [GitHub Issues](https://github.com/meridian-pim/meridian/issues) 维护。新建、查询、评论和关闭事项默认使用 `meridian-pim/meridian`。旧 GitLab 引用保留原出处，不能按同号推断对应的 GitHub Issue。插件仓库按自身约定处理。
- 按[提交技能](.agents/skills/commit-and-push/SKILL.md)审查本任务补丁。关注权限、数据完整性和回归。中文 Angular 格式，每个独立工作块单独提交。已有未提交任务时，切换无关任务前确认如何分组。
- 不把本地 pytest、Vitest 或 make test 当提交门槛。按 [GitHub Actions](.github/workflows/ci.yml) 判断触发条件。主程序只推 GitHub，GitLab 存档由独立任务同步。只有明确要求时推送，随后跟踪对应提交的云端流水线。未推送、无匹配任务、未运行完整测试分别说明。
