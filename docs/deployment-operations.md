# 部署与运维

本文描述当前容器部署、首次初始化、升级和数据库备份恢复流程。源码仓库为 `meridian-pim/meridian`，计划发布的镜像为 `ghcr.io/meridian-pim/meridian`；发布前以实际可访问的镜像为准。

## 生产部署选择

推荐使用 Compose 管理的 PostgreSQL，数据库只加入 Compose 内部网络，不向宿主机或公网发布 5432 端口。已有 PostgreSQL 的部署可继续使用基础 Compose 文件，维持原连接方式。

普通部署只需要 Docker Engine 和 Docker Compose Plugin，不需要 Python、Node 或本地镜像构建工具。当前 GitLab Registry 可能需要项目访问权限；公开 GHCR 镜像待 GitHub 仓库创建和发布配置完成后使用。

### Compose 管理 PostgreSQL（推荐）

```bash
cp .env.example .env
chmod 600 .env
```

在 `.env` 中设置唯一的应用密钥、数据库密码和镜像地址。密码建议使用十六进制，以避免连接串转义：

```bash
openssl rand -hex 32
```

将一个结果填入 `APP_SECRET`，另一个填入 `POSTGRES_PASSWORD`；将 `MERIDIAN_IMAGE` 设置为当前可用镜像。公开发布后，镜像地址为 `ghcr.io/meridian-pim/meridian:<tag>`，以实际发布的标签为准。

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

PostgreSQL 数据保存在 Compose 命名卷 `meridian_pgdata`。不要用 `docker compose down -v` 做日常升级或重启；`-v` 会删除数据库卷。

### 连接外部 PostgreSQL（兼容模式）

继续只使用 `docker-compose.yml`，并在 `.env` 的 `DATABASE_URL` 中填写可从容器访问的 PostgreSQL 地址。为 Meridian 创建独立数据库和最小权限账号；按部署网络限制数据库来源，跨主机连接时启用 TLS。不要将数据库端口公开到互联网。

```bash
docker compose pull
docker compose up -d --no-build
```

连接宿主机数据库时，Linux Compose 已添加 `host.docker.internal` 映射；确认 PostgreSQL 监听容器可达的宿主机接口，并设置防火墙限制。其他主机名可直接写入连接串。

## 初始化与健康状态

缺少 `APP_SECRET`、数据库连接失败或现有数据库结构不完整时，应用会退出。空数据库首次启动会自动迁移到当前版本。浏览器打开实例地址，在 `/setup` 创建第一个管理员；初始化向导不会提供默认账号或默认密码。

- `/health` 是存活探针，只表示应用进程正常响应。
- `/ready` 是就绪探针，同时检查数据库连接。Compose 应用容器使用它作为健康检查。

应用端口默认只绑定 `127.0.0.1:8000`。通过 Caddy、Nginx 等宿主反向代理终止 TLS，并仅向可信代理开放访问。不要直接将应用端口暴露到公网：容器启用了代理头信任，当前绑定方式依赖可信本机代理。

容器以非 root 的 `meridian` 用户运行，根文件系统只读，`/tmp` 使用临时文件系统，启用 `no-new-privileges`，并限制 Docker JSON 日志大小和轮转数量。修改 Compose 时应保留这些约束。

Meridian 支持多个用户的数据隔离，但不提供日历共享或 ACL。插件以宿主进程权限运行，能够访问服务器可访问的数据、文件和网络；只安装经过信任和审查的插件，不应将其视为沙箱。

生产配置按单个 Uvicorn worker 运行，因为应用内调度器不能在多个 worker 中重复启动。水平扩展前需先完成调度器的跨进程协调设计和验证。

## 插件启动与恢复

第三方插件通过 `MERIDIAN_PLUGINS_DIR` 指定，只读取目录下一层的 Python 包。插件作者可以在入口声明 `PLUGIN_API_VERSION = 1`。宿主在调用 `register(ctx)` 前检查声明，未声明的插件按 API v1 处理。声明中的整数与插件自己的 `PLUGIN_VERSION` 分开。

- 正常运行使用默认的 `MERIDIAN_PLUGINS_FAILURE_MODE=strict`。插件启动失败时，日志会记录失败阶段、来源和已知的插件 ID。修复插件后重新启动。
- 需要跳过单个坏插件时，可在应用环境中设置 `MERIDIAN_PLUGINS_FAILURE_MODE=skip`。可归属到单个第三方包的发现、兼容性、导入或 `register` 失败会写入 `meridian.plugins.skipped`。动态用户设置工厂、任务依赖和全局装配失败仍会中止启动。
- 需要立即恢复核心服务时，可在应用环境中设置 `MERIDIAN_PLUGINS_SAFE_MODE=true`，沿用部署时的 Compose 文件参数，运行 `docker compose up -d --no-deps --force-recreate meridian` 重建应用容器。安全模式保留内置插件并跳过整个外部插件目录。修复后移除该变量或设为 `false`，再重建应用容器。

恢复启动保留现有插件配置和数据。暂不可用插件的队列任务会等到插件恢复后再执行，已有待投递提醒继续遵守原到期规则。跳过模式可以在插件导入或登记失败后撤销宿主负责的模块与登记结果。插件代码可能已经执行，因此切换安全模式需要启动新进程。

凭据轮换命令 `meridian external rekey` 严格加载插件设置描述符，用来识别旧版本的加密设置。先恢复插件正常加载，再执行凭据轮换。

## 升级

先备份数据库，再停止应用，拉取目标镜像并执行数据库迁移。应用停止期间不要运行旧版 worker 或其他旧版实例。

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml stop meridian
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull meridian
docker compose -f docker-compose.yml -f docker-compose.postgres.yml run --rm --no-deps meridian meridian migrate
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
docker compose -f docker-compose.yml -f docker-compose.postgres.yml ps
```

使用外部数据库时去掉 `-f docker-compose.postgres.yml`。如果将 `AUTO_MIGRATE=true` 配入 `.env`，应用会在启动时升级已有数据库；默认值为 `false`，因此推荐使用上述显式迁移步骤。只有 `/ready` 返回成功并完成基本登录检查后，才恢复客户端流量。

数据库迁移通常不能通过回退应用镜像自动撤销。发生升级问题时，停止应用并按恢复流程从升级前备份还原；先核对当前版本的迁移兼容性，再决定是否回退应用。

## 备份与恢复

备份数据库和 `.env`。`APP_SECRET` 必须与数据库备份一起安全保管，否则无法解密已有外部服务凭据。不要把 `.env` 或备份上传到公开制品库。

### Compose 管理的 PostgreSQL

```bash
set -eu
umask 077
backup_dir=/var/backups/meridian
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
stamp=$(date -u +%Y%m%dT%H%M%SZ)
tmp="$backup_dir/meridian-$stamp.dump.tmp"
out="$backup_dir/meridian-$stamp.dump"
docker compose -f docker-compose.yml -f docker-compose.postgres.yml exec -T postgres \
  pg_dump -U meridian -Fc meridian > "$tmp"
mv "$tmp" "$out"
chmod 600 "$out"
```

将备份文件复制到独立存储，并定期验证文件可读。Compose 数据卷不是备份；主机或卷损坏会同时影响数据库。

恢复会覆盖目标数据库中的对象和数据。先停止应用，确认备份文件及目标环境，然后运行：

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml stop meridian
docker compose -f docker-compose.yml -f docker-compose.postgres.yml exec -T postgres \
  pg_restore --clean --if-exists --no-owner -U meridian -d meridian - < /path/to/meridian.dump
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
```

应用启动后检查 `/ready`、登录和客户端同步。恢复到新实例时，先创建空数据库，再执行 `pg_restore`；不要在未确认目标库的情况下使用 `--clean`。

### 外部 PostgreSQL

可继续使用 [`scripts/backup.sh`](../scripts/backup.sh)。该脚本需要主机安装 `pg_dump` 和 Python 3（使用 `DATABASE_URL` 拆分连接参数时），默认将 dump 写入 `/var/backups/meridian`，目录权限为 `0700`、文件权限为 `0600`，默认保留 14 天。恢复时使用匹配 PostgreSQL 主版本的 `pg_restore` 和 libpq 连接参数（`PGHOST`、`PGPORT`、`PGUSER`、`PGDATABASE`）；若需密码，建议使用权限为 `0600` 的 `.pgpass`，不要把 SQLAlchemy 格式的 `DATABASE_URL` 直接交给 `pg_restore`。恢复命令为 `pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" backup.dump`；恢复前停止 Meridian 并确认目标数据库。

本项目没有定义固定的 RPO、RTO 或备份保留政策。部署方应按数据重要性设定周期、离机副本和保留期，并安排隔离环境恢复演练。

## CI、镜像与公开发布

- 原 GitLab CI 配置如下。代码和镜像构建或核验输入的变更触发检查。非默认分支已有 MR 时由 MR 流水线执行轻量检查。首次推送非默认分支时与默认分支比较，后续推送与该分支的上一次提交比较。`main` 还会跑 PostgreSQL、DAV、迁移、前端生产构建和容器镜像验收。
- Playwright / Chromium E2E 在代码分支和 MR 流水线上手动触发。PostgreSQL 部署冒烟在 `main` 流水线上手动触发。两个任务均为可选。
- GitLab 仅为受保护的正式版本 tag 构建发布镜像，镜像通过许可证检查后推送到 GitLab Registry。正式 tag 应指向 `main` 上已通过重型流水线的提交。GitLab 主分支应启用成功流水线门禁，直接提交后等待对应流水线成功再打 tag。
- GitHub 首次导入期间停用 Actions。下述流程是原有 GitLab 配置，尚未迁移到 GitHub。
- GitHub Release workflow 通过变量 `MERIDIAN_GITLAB_REGISTRY_IMAGE` 和 secrets `GITLAB_REGISTRY_USER` / `GITLAB_REGISTRY_TOKEN` 从 GitLab Registry 复制正式镜像，然后创建 GitHub Release。目标路径取 GitHub 仓库全名的小写形式，计划使用 `ghcr.io/meridian-pim/meridian`。
- 迁移时需重新核对 GitHub Actions secrets、包可见性和分支规则。纯文档修改应跳过 CI；GitHub 未将路径过滤后跳过的 workflow 设为无条件必需检查，以免文档 PR 被平台挂起。
- 当前镜像只在 AMD64 上完成了既有构建与运行流程；ARM64 尚未验证，不声明支持。
