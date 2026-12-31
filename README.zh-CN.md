# Meridian

[English](README.md) · 简体中文

Meridian 是一个自带 Web 界面、可扩展、对 Agent 友好的自托管日程管理服务。你可以用它管理日程、待办和通讯录，记录工时，还能通过 CalDAV 和 CardDAV 在不同设备上同步日历、待办和联系人。

[用户指南](docs/public/README.md) · [快速部署](#快速部署) · [多端同步](#多端同步) · [记录工时](docs/public/time.md) · [使用 Agent 操作](#使用-agent-操作) · [维护与开发](docs/README.md)

[项目与快速新建](docs/public/organize.md) · [凭证与插件](docs/public/credentials.md) · [部署和升级](docs/operations/README.md) · [开发插件](docs/developers/plugins.md)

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

后来我还加了覆盖层和插件。比如用插件从学校教学系统同步课表和作业，再用覆盖层给课程改个简称。学校换了教室，地点照样会更新。[用 Python 写插件](docs/developers/plugins.md)

## 快速部署

候选版可记录工时；[双轨、暂停和顶栏菜单](docs/public/time.md)需要当前源码。首次部署请用空库，先在受信任的本机完成初始化。

只在首次安装的空目录执行。已有实例请按[升级步骤](docs/deployment-operations.md#升级)操作，保留原数据库和密钥。首次安装推荐从 GHCR 拉取已发布的[候选版 v1.10.0-rc.1](https://github.com/meridian-pim/meridian/releases/tag/v1.10.0-rc.1)。Compose 默认使用 `ghcr.io/meridian-pim/meridian:v1.10.0-rc.1`，提供 Linux AMD64 和 ARM64 镜像。当前 `latest` 标签不可用。

准备好 Git、Docker、Docker Compose 和 OpenSSL。以下命令获取部署配置，Compose 会一起启动 PostgreSQL。

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

编辑 `.env`，将第一串随机值填入 `APP_SECRET`，取消 `POSTGRES_PASSWORD` 行的注释并填入第二串。在 `.env` 中加入下行，确保使用该候选版。旧版 Compose 文件也可用此设置覆盖默认的 `latest`。

```dotenv
MERIDIAN_IMAGE=ghcr.io/meridian-pim/meridian:v1.10.0-rc.1
```

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
```

在 Docker 主机上打开 [127.0.0.1:8000](http://127.0.0.1:8000/) 创建首个管理员。跨设备访问前配置 HTTPS 反向代理。升级前阅读版本说明并备份数据库及配套的 `.env`。[部署、升级和备份](docs/deployment-operations.md)

<details>
<summary>从源码试用未发布的分支</summary>

候选版只包含发布时的代码。要试用分支上的新功能，请在独立的源码目录检出目标分支，按上文准备新的 `.env`，将拉取和启动命令换成下面这条。它会构建 `meridian:local` 并启动开发数据库。已有实例时请使用独立的 Docker 主机，并确保端口 5432 和 8000 空闲。

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up -d --build
```

旧版源码部署升级时，保留原项目目录、数据库配置和 `MERIDIAN_IMAGE=meridian:local`。基础配置已移除 `build`，请按[升级步骤](docs/deployment-operations.md#升级)用 `docker build -t meridian:local .` 替换拉取应用镜像的步骤。

</details>

## 多端同步

在「设置 → 密码与凭证」（RC.1 为「账户与安全」）里为设备创建 DAV 应用密码，再把服务器的 HTTPS 地址、用户名和应用密码填入 CalDAV 或 CardDAV 客户端。[客户端配置](docs/public/clients.md)

## 使用 Agent 操作

启用 MCP 后，在同一凭证页创建 MCP 令牌。给 Agent 配置 Streamable HTTP 地址 `https://你的域名/mcp` 和 Bearer 令牌，就能让它查日程、记待办或更新联系人。比如「看看下周四有什么安排」。

## 近况与贡献

我自己每天都在用 Meridian，最近改得也挺快。插件系统还在完善，Web 端有些操作也可以做得更顺手。欢迎提 Issue 或直接发 PR。

如果你遇到了同步问题，麻烦带上客户端名称、版本和复现步骤。贴截图或日志前，记得隐去个人信息和凭据。

[开发指南](DEVELOPMENT.md) · [全部截图](docs/screenshots/README.md)

## 许可证

[MIT](LICENSE) © 2026 He Xianglong (Loong)。欢迎商用和二次开发。
