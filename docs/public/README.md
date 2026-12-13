# Meridian 用户文档

> **公开发布资料待补全：** 最终品牌文案、Logo、GitHub 仓库地址和开发者公开身份尚未确定。本文档使用“Meridian”作为当前项目标识，不代表最终品牌文案；发布前需替换下文的占位内容。

Meridian 是一套自托管的个人信息管理服务，将日历、待办事项和联系人放在同一实例中，并提供 Web 界面、CalDAV、CardDAV、REST API 和 MCP 接口。

**Logo：** `[待定：公开发布前添加正式 Logo]`  
**GitHub：** `[待定：公开仓库地址]`  
**开发者：** `[待定：公开身份与署名方式]`

## 从这里开始

- [产品功能与适用场景](product.md)
- [快速部署](quick-start.md)
- [日历与通讯录客户端配置](clients.md)
- [常见问题](faq.md)
- [最终发布验收清单](release-checklist.md)

## 版本和支持边界

此文档基于仓库 `dev` 分支当前实现编写，不代表已发布版本或对所有第三方客户端的兼容承诺。功能状态、部署要求和已知限制以[当前实现状态](../current-state.md)、[部署与运维](../deployment-operations.md)和[已知问题](../known-issues.md)为准。客户端实际兼容性仍需按发布验收清单完成验证。

当前版本、数据库迁移和待验证事项见[当前实现状态](../current-state.md)；公开镜像地址尚待 GitHub 仓库创建和发布配置完成。Docker Compose 文件中的 GitLab Registry 默认镜像可能需要项目访问权限，请按[快速部署](quick-start.md)设置可访问的镜像。

## 许可

项目主体使用 MIT License。第三方依赖和发行物许可材料见仓库根目录的 `THIRD-PARTY-NOTICES.md` 及[依赖许可审查记录](../release/dependency-license-audit.md)。
