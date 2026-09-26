状态：已完成（集成测见 needs-human/02-integration-tests-no-postgres.md）

# 03 · 任务详情 GET

范围：**中**（补齐 HTTP 详情，对齐 CLI `jobs show`）。本批 2 条。

主要文件：`src/meridian/api/v1/admin.py` 或拆出的 jobs 路由、`api/schemas/admin.py`、`domain/jobs/service.py`（已有 `get_run` / `get_queue_item`）、`tests/integration/test_api_admin.py`、`docs/04-url-namespace.md` / `docs/10-jobs.md`（若 01 未写细则则补齐）。

不要顺手改：错误日志表（[02](02-error-log-backend.md)）；不要大改 `JobsPanel`（[04](04-jobs-ui.md)）。

## 怎么做

**等 [02](02-error-log-backend.md) 完成后再开本批**（降低与 `schemas/admin.py` / 路由挂载冲突）。本批内两条可同一子代理串行。

1. （须串行，依赖 02 已合并）实现 GET 详情 + 404/权限 + 测试。
2. 子代理不指定 `model`（除非用户点名）。若 02 已引入独立 router 风格，jobs 详情可跟同一风格拆文件，但**不要**同时改错误日志 handler。

做完跑：`test_api_admin` 中 jobs 相关；必要时 CLI 回归不必强制。子代理不要 commit。

---

## Run / Queue 详情端点

- **目标：** 管理端可根据 id 取单条 run（及约定的 queue 项）的完整字段，含未截断的 `error` / `last_error` 与 `progress` / `checkpoint` / `stats` / `payload`。
- **位置：** 路径以 [01](01-adr-and-contracts.md) 为准；复用 `_run_out` / `_queue_item_out`；`JobService.get_run` / `get_queue_item`。
- **思路：** 列表接口已有全文 error，详情是为稳定按 id 拉取、避免 UI 依赖「当前页是否还有这行」。hidden job 的可见性与 list 的 `include_hidden` 规则对齐（写清：详情是否允许看 hidden）。**不要**再引入第二种错误字段名；**不要**在详情里做同步 `last_error` 聚合（那是 External Sync 页）。

---

## 契约与 OpenAPI

- **目标：** 生成类型与文档和实现一致；前端 [04](04-jobs-ui.md) 可直接调。
- **位置：** `make gen-types`；`docs/04-url-namespace.md`、`docs/10-jobs.md` 若仍写「不要发明 REST」则改成现状。
- **思路：** query/path 参数命名稳定；错误码用现有 `not_found` / 权限模式。**不要**为详情单独发明分页。
