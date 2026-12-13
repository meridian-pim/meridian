# Phase 11 · 兼容性测试与发布

**里程碑 M5 —— 第一版发布。**

## 目标

建立客户端测试矩阵并逐格验证，补齐部署、备份、安全，把系统从"我在用"
推到"可以稳定长期依赖"。

## 前置

Phase 9 与 Phase 10 完成。

## 任务

### 11.1 测试矩阵

对每个客户端 × 每个场景逐格验证，结果记录在 `docs/compatibility.md`。

**客户端**

- [ ] iPhone（Calendar / Reminders / Contacts）
- [ ] iPad
- [ ] macOS Calendar
- [ ] macOS Reminders
- [ ] macOS Contacts
- [ ] Android 主流第三方 DAV 同步工具
- [ ] KDE KOrganizer
- [ ] KDE KAddressBook
- [ ] Thunderbird
- [ ] Windows 第三方 DAV 客户端
- [ ] Web UI（Chrome / Safari / Firefox）

**场景**（来自[产品定义](../00-product.md) 第十一阶段）

- [ ] 首次同步
- [ ] 增量同步
- [ ] 离线后恢复
- [ ] 删除同步（含离线期间被删除）
- [ ] 多客户端同时修改
- [ ] ETag 冲突
- [ ] 重复事件（含只改一次、只删一次）
- [ ] 时区（跨时区事件、DST 边界）
- [ ] 全天事件（含跨天）
- [ ] VALARM
- [ ] VTODO（含完成状态、优先级、截止日期）
- [ ] 标签（`CATEGORIES` 往返不丢失）
- [ ] 联系人图片（大 PHOTO）
- [ ] 大量数据（5000 事件 + 2000 联系人）

矩阵中每个失败格子的处理流程：抓包 → 存 fixture → 写回归测试 → 修 → 重测。
无法修的（客户端自身缺陷）记录在 `docs/compatibility.md` 的"已知限制"里，
并考虑是否加 Client Profile。

### 11.2 压力与规模

- [ ] 生成 5000 事件（含 500 个重复事件）+ 2000 联系人的测试数据集
- [ ] 首次同步耗时测量（Apple 客户端）
- [ ] `PROPFIND Depth: 1` 在 5000 资源集合上的响应时间与内存占用
- [ ] `calendar-query` + `time-range` 的 P95
- [ ] occurrence 表规模与展开 job 耗时
- [ ] 搜索 P95
- [ ] 数据库体积与索引占比
- [ ] 找出并修掉最慢的三个查询

### 11.3 安全清单

逐项确认[产品定义](../00-product.md) 第三十四节：

- [ ] PostgreSQL 使用独立最小权限用户（仅所需库的 DML/DDL）
- [ ] 密码不硬编码进镜像；`APP_SECRET` 缺失时拒绝启动
- [ ] 环境变量 / Docker Secret 注入
- [ ] 外部 CalDAV 密码加密保存，日志与 API 均不泄露
- [ ] REST 鉴权（会话 cookie + CSRF）
- [ ] MCP 鉴权（Bearer token，不允许公网匿名）
- [ ] DAV 独立认证（应用密码，与登录密码分离）
- [ ] CSRF 防护验证
- [ ] iframe 允许来源可配置
- [ ] 请求频率限制
- [ ] 登录失败限制与锁定
- [ ] `audit_log` 覆盖登录、鉴权失败、凭证签发/吊销、删除、恢复
- [ ] 依赖漏洞扫描（`uv` 锁定版本 + 扫描工具）
- [ ] 生产环境 `DAV_DEBUG_LOG=false` 且无法在 UI 打开

### 11.4 部署与运维

- [ ] `Dockerfile` 最终化：多阶段、非 root 用户、健康检查、镜像尽量小
- [ ] `docker-compose.yml`：连接外部 PostgreSQL，环境变量与 secret 示例完整
- [ ] 反向代理配置样例（Caddy 与 Nginx），含：
      - [ ] `/.well-known/caldav` 与 `/.well-known/carddav` 重定向
      - [ ] 允许 `PROPFIND` 等非标准方法透传
      - [ ] 请求体大小上限（大 PHOTO）
      - [ ] 超时设置（首次同步可能很慢）
- [ ] 启动时自动执行 `alembic upgrade head`（可开关）
- [ ] 优雅关闭：等待进行中的请求与 job
- [ ] 单 worker 的说明与将来多 worker 的 advisory lock 路径

### 11.5 备份与恢复

- [ ] `pg_dump` 定时备份脚本 + 保留策略（日/周/月）
- [ ] 应用配置备份（`.env` 与 compose 文件，密钥单独保管）
- [ ] **完整恢复演练**：从备份在一台干净机器上恢复，验证客户端能继续同步
- [ ] `Export Calendar → ICS` 与 `Export Contacts → VCF` 可用（灾难恢复兜底）
- [ ] 备份文档写明 RPO / RTO 与具体操作步骤

### 11.6 文档收口

- [x] 根 `README.md` 改为当前状态与快速开始；总计划书迁至 [`docs/00-product.md`](../00-product.md)
- [ ] 发布前再核一次 README 快速开始与产品定义仍准确
- [ ] `docs/compatibility.md`：测试矩阵结果与已知限制
- [x] `docs/deployment-operations.md`：部署、初始化、升级和备份恢复操作说明
- [ ] 在隔离环境完成迁移升级与备份恢复演练，并按结果补充兼容性记录
- [ ] `docs/operations.md`：常见故障与排查（客户端不同步、同步变慢、投影漂移）
- [ ] 所有 ADR 补齐
- [ ] `docs/08-roadmap.md` 全部阶段标记完成

### 11.7 发布

- [ ] 版本号 `v1.0.0`，打 tag
- [ ] CHANGELOG
- [ ] 镜像 `meridian:1.0.0` 与 `meridian:latest`
- [ ] 在正式环境部署并连续观察两周

## 交付物

```text
docs/compatibility.md
docs/deployment.md
docs/operations.md
deploy/**（最终版）
scripts/backup.sh / restore.sh / gen-test-data.py
Dockerfile / docker-compose.yml（最终版）
CHANGELOG.md
```

## 验收标准

[产品定义](../00-product.md) 第四十节「第一版成功标准」的全部条目通过，另外：

1. 测试矩阵中第一优先级客户端（iPhone / iPad / macOS / Android DAV / KDE）
   的全部场景通过，或已知限制有明确记录与规避方案。
2. 5000 事件 + 2000 联系人下，首次同步与日常增量同步在可接受时间内完成。
3. 安全清单每一项均已确认。
4. 完成过一次真实的备份恢复演练。
5. 正式环境连续运行两周无数据丢失、无需人工干预。

## 不做

[产品定义](../00-product.md) 第三十九节列出的全部内容。第一版到此为止。
