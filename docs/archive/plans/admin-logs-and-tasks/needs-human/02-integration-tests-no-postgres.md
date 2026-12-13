# 02 / 03 集成测未在执行环境跑通

- 计划：`02-error-log-backend.md`、`03-job-detail-api.md`
- 不确定 / 已跳过：本机无可用 PostgreSQL（`:5432`），未能跑
  `tests/integration/test_error_logs.py` 与 `test_api_admin` 中 jobs 详情用例。
- 单元测已过：`tests/unit/test_error_log_sink.py`（4 passed）。
- 建议：有库后执行
  `uv run pytest tests/integration/test_error_logs.py tests/integration/test_api_admin.py -q -k 'error_log or job'`
