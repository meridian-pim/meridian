# 部署与运维

本文描述容器部署、首次初始化、升级和数据库备份恢复流程。源码仓库为 `meridian-pim/meridian`，镜像地址为 `ghcr.io/meridian-pim/meridian`，已发布版本见 [GitHub Releases](https://github.com/meridian-pim/meridian/releases)。

[首次部署](operations/README.md) · [English setup and upgrades](operations/en/README.md)

## 生产部署选择

推荐使用 Compose 管理的 PostgreSQL，数据库只加入 Compose 内部网络，不向宿主机或公网发布 5432 端口。已有 PostgreSQL 的部署可继续使用基础 Compose 文件，维持原连接方式。

首次部署见[快速部署](public/quick-start.md)。试用预发布请使用独立数据库，指定完整 RC 标签。若无法访问 GHCR，按对应 Release 的说明校验并导入镜像归档，跳过应用镜像的 `pull` 步骤。

### Compose 管理 PostgreSQL（推荐）

```bash
cp .env.example .env
chmod 600 .env
```

在 `.env` 中设置唯一的应用密钥和数据库密码。密码建议使用十六进制，以避免连接串转义：

```bash
openssl rand -hex 32
```

分别生成随机值填入 `APP_SECRET` 和 `POSTGRES_PASSWORD`。基础配置默认拉取候选版 `ghcr.io/meridian-pim/meridian:v1.10.0-rc.1`。如需指定其他已发布版本，在 `.env` 设置 `MERIDIAN_IMAGE`，填写带完整版本标签的镜像地址。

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

Meridian 支持多个用户的数据隔离，但不提供日历共享或 ACL。旧版插件在宿主内执行，当前源码的 [SDK v2](plugin-sdk-v2.md) 使用独立虚拟环境和子进程。两者都只应运行可信代码；子进程不是安全沙箱。管理员强制开启用户组件不会代替个人授权。

生产配置按单个 Uvicorn worker 运行，因为应用内调度器不能在多个 worker 中重复启动。水平扩展前需先完成调度器的跨进程协调设计和验证。

## 服务端崩溃记录

管理员在“管理后台 → 日志 → 崩溃记录”查看本机报告。普通请求的 500、已隔离的插件子进程失败和正常重启不计入。配置校验、数据库预检或插件装配导致宿主启动中止时，报告会保留到服务恢复后。一般错误仍按原有日志设置处理。

- 升级时同时使用包含本功能的镜像和新版 Compose，保留默认的 `meridian serve` 命令。基础 Compose 当前指定的旧候选镜像不含本功能。容器根目录仍只读，新增命名卷 `meridian_crashes` 挂在 `/app/.meridian-crashes`，只允许服务用户（UID/GID 1001）读写。已有空卷或绑定目录要核对属主。无需数据库迁移。
- 源码运行时默认使用工作目录下的 `.meridian-crashes`，可用 `meridian serve --crash-dir /专用持久目录` 指定位置。不同部署分开存放，重启沿用同一目录。使用支持本机文件锁、原子替换和同步写入的本地文件系统。不要用临时目录、网络共享或跨实例复用的备份。数据库备份不包含这些文件。回退时停服并换回旧镜像和启动命令，可保留独立卷，勿用 `down -v` 清理。
- Windows 上报告文件继承专用目录的访问控制列表（ACL），使用已有目录时请核对访问权限。各平台均在原子替换前同步文件内容。POSIX 另同步目录，Windows 突然断电时最近的目录变更可能丢失。
- 每次运行持有独立的文件锁，启动时和进入主循环后约每分钟写入确认时间。下次启动时，只有留下有效标记且锁已释放的运行才会被记为“异常退出，原因未知”。强杀、断电等无法由进程确定原因或准确发生时间。界面分别显示最后确认和发现时间，缺少证据时不推断内存耗尽。锁槽位上限为 16，生产仍只支持单 worker。
- 最多保留最近 50 条，每条不超过 4 KiB。仅记录随机运行编号、时间、版本、类别、允许的异常类型及最多 12 个模块名和行号。不会保存异常消息、源码、局部变量、环境变量、完整路径或请求内容，不上传报告。白名单以外的异常类型归为 `Exception`，没有可用帧时不显示堆栈。
- 记录功能失效不阻止启动。进程进入监测前退出、记录目录丢失或不可写、磁盘故障、直接运行 Uvicorn 或开发模式 `--reload` 都可能没有报告。若正常退出时存储故障导致标记无法清理，下一次启动也可能只看到原因未知的记录。已有容器标准输出和错误日志的保留与访问策略仍需单独管理。

## 插件启动与恢复

第三方插件通过 `MERIDIAN_PLUGINS_DIR` 指定，只扫描下一级目录。带 `meridian.toml` 的 [SDK v2 插件](plugin-sdk-v2.md) 需要与实际运行环境匹配的独立 `.venv`。清单或版本检查失败会跳过该插件，管理员可在插件列表查看原因。变更代码和环境时停止旧进程，确认部署完整后重新启动。

旧版 Python 包的插件作者可以在入口声明 `PLUGIN_API_VERSION = 1`。宿主在调用 `register(ctx)` 前检查声明，未声明的插件按 API v1 处理。声明中的整数与插件自己的 `PLUGIN_VERSION` 分开。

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

<details>
<summary>升级旧版源码部署</summary>

基础文件已移除 `build`，单独执行 `up --build` 会复用已有镜像。保留原 Compose 项目、数据库卷和 `.env`，确认 `MERIDIAN_IMAGE=meridian:local`。备份后在原目录检出目标版本，用以下命令替换上面的 `pull meridian`，再继续迁移和启动。开发用的 `docker-compose.local.yml` 会切换数据库，升级时请沿用原来的 Compose 文件组合。

```sh
docker build -t meridian:local .
```

</details>

使用外部数据库时去掉 `-f docker-compose.postgres.yml`。如果将 `AUTO_MIGRATE=true` 配入 `.env`，应用会在启动时升级已有数据库；默认值为 `false`，因此推荐使用上述显式迁移步骤。只有 `/ready` 返回成功并完成基本登录检查后，才恢复客户端流量。

本分支的迁移终点是 `0050`。从 `0045` 升级前，停止所有写入并备份数据库和配套密钥。恢复时使用同一备份时点的数据库、密钥及兼容镜像。

- `0050` 在任一个人凭据已轮换时阻止降级，防止旧会话或旧确认重新生效。
- `0049` 在有项目文件夹、日程或工时关联项目时阻止降级。`0048` 在有联动计时裁决时阻止降级。
- `0047` 降级会删除联动操作及回执，保留原生工时。先停设备写入并备份日志，丢失回执的队列需逐条核对。`0046` 降级会移除项目及待办归属和父子关系，保留 DAV 原文。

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

主程序通过 [GitHub Actions](../.github/workflows/ci.yml) 在 GitHub 托管的标准 Runner 上运行[各项检查](../.github/workflows/checks.yml)。GitLab 存档独立运行，开发者只向 GitHub 推送。CI 不需要生产凭据、私有插件或内部网络。

| 触发方式 | 检查范围 |
|---|---|
| 分支推送和 PR | 锁文件、Ruff、mypy、pytest 全套（PostgreSQL 17、升级、DAV、覆盖率）、前端类型与 lint、Vitest、生产构建、OpenAPI 类型和 Chromium 桌面 E2E |
| 推送 main | 另跑移动端模拟、生产构建离线恢复、Python 兼容性、Linux AMD64 镜像部署验收及 CodeQL 静态扫描 |
| 夜间、手动和推送 CI 工作流或执行脚本变更 | 包含主线测试与镜像验收，增加 Firefox、WebKit 和 Linux ARM64 原生镜像部署验收。CodeQL 仅在推送 main 时运行 |

- 在 Actions 中选择 Meridian CI → Run workflow，指定分支即可手动执行完整回归。普通文档变更跳过重任务，许可证和镜像核验材料仍受检查。分支保护可使用固定的 `CI result` 检查。
- 若要在推送修复时复验完整矩阵，可在本次推送最后一条提交的说明中单独写一行 `CI: full`。该标记仅对分支推送生效，也可覆盖普通文档跳过规则。PR 仍按合并结果执行常规检查。
- 定时任务由默认分支每天北京时间 03:25 发起。按 GitHub 仓库活动时间查前一自然日各分支的推送和合并，比较当天首尾差异，选择最后的提交并按 SHA 去重。无变更或近期已手动完整通过的提交无需重复回归。查询失败会报告错误。具体运行时间可能受平台排队影响。
- 重新运行按原运行的创建时间选日期，已不可取的提交记入日志并跳过。超过一周活动查询窗口时改用手动完整回归。旧分支缺少执行脚本时，夜间任务从调度时的主线取对应脚本和配套 Playwright 配置。应用代码与测试用例仍取待测提交。
- 主线使用 CodeQL 扫描 Python 和 JavaScript/TypeScript（含 Vue），结果写入 GitHub 的代码扫描页面。规则与旧 GitLab Semgrep 有差异。只有独立的主线扫描任务授予 `security-events: write`。
- 兼容性任务在 Linux x64/ARM64、Windows x64 和 macOS ARM64 上分别用 Python 3.13、3.14 验证无缓存安装生产依赖的预编译包，再检查导入和单元测试。矩阵表示待验证目标，实际支持情况以通过的结果为准。
- 每个浏览器任务使用独立的临时 PostgreSQL、测试账号和后端托管的前端生产构建。失败时保留 Playwright 报告和诊断文件 3 天。禁止向公共 CI 注入真实用户数据。
- 镜像验收覆盖许可证、非 root 用户、版本信息、Compose 配置、迁移、就绪和首次管理员初始化。常规 CI 不发布镜像、不创建 Release、不部署。旧的 GitLab 镜像转发流程已停用。

### 手动发布候选版本

1. 统一 Python 和前端版本，更新 `CHANGELOG.md`，添加 `docs/release/<tag>.md`。例如 `v1.10.0-rc.1` 对应 Python 版本 `1.10.0rc1` 和 npm 版本 `1.10.0-rc.1`。
2. 将候选提交推送到 `main`，在推送末条提交的正文单独写一行 `CI: full`。确认完整矩阵及两项 CodeQL 通过，逐项核实告警。获得发布授权后，为该提交创建带注释的 RC 标签并只推送这个标签。
3. 在 Actions 中选择 [Meridian prerelease](../.github/workflows/prerelease.yml)，从 `main` 手动运行，输入刚才的标签。工作流会核对版本、当前主线、标签及同一提交的 CI 结果。只接受 `vX.Y.Z-rc.N`，普通推送和外部 PR 都不会触发发布。
4. 两个原生 Linux 运行器分别验收并导出镜像。发布任务使用仓库临时令牌将镜像推送到 GHCR，按架构摘要合成版本索引，并在 GitHub 预发布中附上两个压缩包、校验文件和镜像摘要。该流程不更新 `latest`，也不部署。
5. 首次发布后检查包的可见性。在无登录凭据的环境验证匿名拉取、索引摘要和两种平台。包若仍为私有，可先用 Release 中的归档。已有同名 Release 或草稿时先核对现有产物，勿移动已发布标签。正式版仍须单独完成[发布验收](public/release-checklist.md)。
