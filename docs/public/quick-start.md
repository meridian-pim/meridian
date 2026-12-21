# 快速部署

此页给出首次部署路径。镜像仓库、升级、数据库恢复、反向代理和长期运维细节见[部署与运维](../deployment-operations.md)。

## 准备

- 一台安装 Docker Engine 和 Docker Compose Plugin 的 Linux 主机。
- 可从主机访问的 Meridian 容器镜像。计划公开的 GHCR 镜像尚未发布，发布前请使用可访问的镜像或自行构建。
- 一个域名及 HTTPS 反向代理用于公开访问。应用容器默认只绑定到本机 `127.0.0.1:8000`。

## 启动

从项目源码或正式发行包取得 `docker-compose.yml`、`docker-compose.postgres.yml` 和 `.env.example`，放到部署目录后复制配置。源码见 [meridian-pim/meridian](https://github.com/meridian-pim/meridian)。没有可用镜像时，请先按[源码构建步骤](../../README.zh-CN.md#快速部署)启动。

```bash
cp .env.example .env
chmod 600 .env
openssl rand -hex 32
```

编辑 `.env`，设置随机且私有的 `APP_SECRET`、`POSTGRES_PASSWORD` 和可访问的 `MERIDIAN_IMAGE`。下面镜像名只是格式示例；发布前须替换占位符为实际可拉取的镜像标签：

```dotenv
APP_SECRET=替换为openssl生成的随机值
POSTGRES_PASSWORD=另一个随机密码
MERIDIAN_IMAGE=ghcr.io/meridian-pim/meridian:<tag>
```

拉取镜像并启动应用与 PostgreSQL：

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

打开 `https://<你的域名>/`，首次启动会进入设置向导，由你创建第一个管理员；系统不提供默认管理员账号或默认密码。随后由管理员创建普通用户。

确认应用可用：

```bash
curl -fsS https://<你的域名>/health
curl -fsS https://<你的域名>/ready
```

`/health` 检查进程响应，`/ready` 还检查数据库连接。日历或通讯录客户端应使用独立 DAV 应用密码，配置方法见[客户端指南](clients.md)。

## 部署后必做

1. 在反向代理启用 HTTPS，并只允许可信代理访问应用监听端口。不要直接把应用端口暴露到公网。
2. 按[备份与恢复说明](../deployment-operations.md#备份与恢复)备份数据库和 `.env`；`APP_SECRET` 丢失会导致已保存的外部服务凭据无法解密。
3. 计划升级时先备份数据库，再按[升级流程](../deployment-operations.md#升级)停止旧实例并运行迁移。
4. 不要对含有数据的 Compose 项目运行 `docker compose down -v`；该命令会删除数据库卷。

若连接已有 PostgreSQL，可不使用 `docker-compose.postgres.yml`，并在 `.env` 设置容器可访问的 `DATABASE_URL`。数据库须使用独立账号；不要把 PostgreSQL 端口直接暴露到互联网。其他部署细节仍以[部署与运维](../deployment-operations.md)为准。
