# Meridian

[English](README.md) · 简体中文

Meridian 是一个自带 Web 界面、可扩展、对 Agent 友好的自托管日程管理服务。你可以用它管理日程、待办和通讯录，记录工时，还能通过 CalDAV 和 CardDAV 在不同设备上同步日历、待办和联系人。

[快速部署](#快速部署) · [多端同步](#多端同步) · [使用 Agent 操作](#使用-agent-操作) · [文档](docs/README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/zh/week-dark.png">
  <img alt="周视图中的个人安排和学校课表" src="docs/screenshots/zh/week-light.png" width="100%">
</picture>

<details>
<summary>更多截图 · 今天、日程详情和工时记录</summary>

**今天的日程和待办**

![今天的日程和待办](docs/screenshots/zh/today.png)

**查看日程详情、写评论或开始计时**

![查看日程详情、写评论或开始计时](docs/screenshots/zh/event.png)

**一天的工时记录**

![一天的工时记录](docs/screenshots/zh/time.png)

</details>

## 为什么做 Meridian？

我想找个免费开源、能独立部署的日历，既支持 CalDAV，又有个好看好用的 Web 界面。找了一圈没找到合适的，干脆自己写了一个。[完整故事](docs/why-meridian.zh-CN.md)

后来我还加了覆盖层和插件。比如用插件从学校教学系统同步课表和作业，再用覆盖层给课程改个简称。学校换了教室，地点照样会更新。[用 Python 写插件](docs/14-plugin-api.md)

## 快速部署

试用候选版本时，可从 [GitHub Releases](https://github.com/meridian-pim/meridian/releases) 获取 Linux AMD64 或 ARM64 镜像。请指定完整的 RC 标签，预发布不会更新 `latest`。升级前先阅读该版迁移说明，并同时备份数据库和配套的 `.env`。

准备好 Docker、Docker Compose 和 OpenSSL，从源码构建 Meridian，数据库由 Compose 一起启动。

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

在 `.env` 中用第一串随机值设置 `APP_SECRET`，用第二串设置 `POSTGRES_PASSWORD`，再加一行 `MERIDIAN_IMAGE=meridian:local`。

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --build
```

在本机打开 [127.0.0.1:8000](http://127.0.0.1:8000/) 创建管理员账号。跨设备访问前请配置 HTTPS 反向代理。备份数据库时请一并保存 `.env`。[部署、升级和备份](docs/deployment-operations.md)

## 多端同步

在「设置 → 密码与凭证」里为设备创建 DAV 应用密码，再把服务器的 HTTPS 地址、用户名和应用密码填入 CalDAV 或 CardDAV 客户端。[客户端配置](docs/public/clients.md)

## 使用 Agent 操作

启用 MCP 后，在「设置 → 密码与凭证」中创建 MCP 令牌。给 Agent 配置 Streamable HTTP 地址 `https://你的域名/mcp` 和 Bearer 令牌，就能让它查日程、记待办或更新联系人。比如「看看下周四有什么安排」。

## 近况与贡献

我自己每天都在用 Meridian，最近改得也挺快。插件系统还在完善，Web 端有些操作也可以做得更顺手。欢迎提 Issue 或直接发 PR。

如果你遇到了同步问题，麻烦带上客户端名称、版本和复现步骤。贴截图或日志前，记得隐去个人信息和凭据。

[开发指南](DEVELOPMENT.md) · [全部截图](docs/screenshots/README.md)

## 许可证

[MIT](LICENSE) © 2026 He Xianglong (Loong)。欢迎商用和二次开发。
