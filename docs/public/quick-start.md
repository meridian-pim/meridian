# 快速部署

简体中文 · [English](en/quick-start.md) · [用户指南](README.md)

此页给出首次部署路径。镜像仓库、升级、数据库恢复、反向代理和长期运维细节见[部署与运维](../deployment-operations.md)。

## 首次启动

以下采用仓库默认候选版，适合在独立环境中试用和验证升级。首次安装可从 GHCR 拉取已发布的[候选版 v1.10.0-rc.1](https://github.com/meridian-pim/meridian/releases/tag/v1.10.0-rc.1)。Compose 默认使用 `ghcr.io/meridian-pim/meridian:v1.10.0-rc.1`，提供 Linux AMD64 和 ARM64 镜像。当前 `latest` 标签不可用。

准备好 Git、Docker、Docker Compose、curl 和 OpenSSL。只在首次安装的空目录中执行以下命令。若已有 `.env`，先停下核对[升级步骤](../deployment-operations.md#升级)，不要覆盖。以下命令获取部署配置，Compose 会一起启动 PostgreSQL。

```sh
git clone https://github.com/meridian-pim/meridian.git
cd meridian
cp -n .env.example .env
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
```

编辑 `.env`，不要在共享终端生成或展示密钥。将第一串随机值填入 `APP_SECRET`，取消 `POSTGRES_PASSWORD` 行的注释并填入第二串。在 `.env` 中加入下行，确保使用该候选版。旧版 Compose 文件也可用此设置覆盖默认的 `latest`。

```dotenv
MERIDIAN_IMAGE=ghcr.io/meridian-pim/meridian:v1.10.0-rc.1
```

```sh
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

若无法访问 GHCR，可按 Release 说明下载对应架构的镜像归档和 `SHA256SUMS`，校验后执行 `docker load`。确认导入镜像的标签与 Compose 配置一致，跳过应用镜像的拉取。首次部署仍需获取 PostgreSQL 镜像。

先保持入口仅限本机访问。在 Docker 主机打开 [127.0.0.1:8000](http://127.0.0.1:8000/)，按 `/setup` 向导创建首个管理员，再由管理员创建普通用户。确认应用可用：

```sh
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/ready
```

`/health` 检查进程响应，`/ready` 还检查数据库连接。日历或通讯录客户端应使用独立 DAV 应用密码，配置方法见[客户端指南](clients.md)。

<details>
<summary>从源码试用未发布的分支</summary>

候选版只包含发布时的代码。要试用分支上的新功能，请在独立的源码目录检出目标分支，按上文准备新的 `.env`，将拉取和启动命令换成下面这条。它会构建 `meridian:local` 并启动开发数据库。已有实例时请使用独立的 Docker 主机，并确保端口 5432 和 8000 空闲。

```sh
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up -d --build
```

旧版源码部署升级时，保留原项目目录、数据库配置和 `MERIDIAN_IMAGE=meridian:local`。基础配置已移除 `build`，请按[升级步骤](../deployment-operations.md#升级)用 `docker build -t meridian:local .` 替换拉取应用镜像的步骤。

</details>

[升级与回退](../operations/README.md) · [创建第一个项目](organize.md)

## 部署后必做

1. 在反向代理启用 HTTPS，并只允许可信代理访问应用监听端口。不要直接把应用端口暴露到公网。
2. 按[备份与恢复说明](../deployment-operations.md#备份与恢复)备份数据库和 `.env`，在独立环境试恢复；`APP_SECRET` 丢失会导致已保存的外部服务凭据无法解密。
3. 升级前确认备份可恢复。按[升级流程](../deployment-operations.md#升级)停旧服务，使用目标镜像迁移再启动。当前分支需要 `0050`，RC.1 到 `0044`。不要让旧程序连接已升级的新库；回退需匹配备份。
4. 不要对含有数据的 Compose 项目运行 `docker compose down -v`；该命令会删除数据库卷。

若连接已有 PostgreSQL，可不使用 `docker-compose.postgres.yml`，并在 `.env` 设置容器可访问的 `DATABASE_URL`。数据库须使用独立账号；不要把 PostgreSQL 端口直接暴露到互联网。其他部署细节仍以[部署与运维](../deployment-operations.md)为准。

登录后试试[记录工时](time.md)或[连接设备](clients.md)。
