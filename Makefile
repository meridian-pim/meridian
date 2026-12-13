.DEFAULT_GOAL := help
SHELL := /bin/bash

UV      ?= uv
COMPOSE ?= docker compose
DEV_DB  := docker-compose.dev.yml

.PHONY: help
help: ## 显示可用命令
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# --- 安装 -------------------------------------------------------------------

.PHONY: start
start: ## 一键启动（Compose：本地 PostgreSQL + 应用）
	@test -f .env || { echo "缺少 .env：请执行 cp .env.example .env 并填写 APP_SECRET"; exit 1; }
	$(COMPOSE) -f docker-compose.yml -f $(DEV_DB) -f docker-compose.local.yml up --build --force-recreate

.PHONY: install
install: ## 安装后端与前端依赖
	$(UV) sync
	cd frontend && npm install

.PHONY: hooks
hooks: ## 安装 pre-commit hook
	$(UV) run pre-commit install

# --- 开发 -------------------------------------------------------------------

.PHONY: dev
dev: ## 同时启动后端与前端 dev server
	@trap 'kill 0' EXIT; \
	$(MAKE) dev-api & \
	$(MAKE) dev-web & \
	wait

.PHONY: dev-api
dev-api: ## 启动后端（8000，自动重载）
	$(UV) run uvicorn meridian.main:create_app --factory --reload --port 8000

.PHONY: dev-web
dev-web: ## 启动前端 dev server（5173）
	cd frontend && npm run dev

# --- 数据库 -----------------------------------------------------------------

.PHONY: db-up
db-up: ## 启动本地开发用 PostgreSQL
	$(COMPOSE) -f $(DEV_DB) up -d
	@echo "等待数据库就绪..."
	@until $(COMPOSE) -f $(DEV_DB) exec -T postgres pg_isready -U meridian >/dev/null 2>&1; \
		do sleep 1; done
	@echo "就绪。"

.PHONY: db-down
db-down: ## 停止本地 PostgreSQL
	$(COMPOSE) -f $(DEV_DB) down --remove-orphans

.PHONY: db-reset
db-reset: ## 删库重建并迁移到最新（会丢数据）
	$(COMPOSE) -f $(DEV_DB) down -v --remove-orphans
	$(MAKE) db-up
	$(MAKE) migrate

.PHONY: migrate
migrate: ## 应用全部迁移
	$(UV) run alembic upgrade head

.PHONY: downgrade
downgrade: ## 回退一个迁移
	$(UV) run alembic downgrade -1

.PHONY: revision
revision: ## 生成迁移，用法：make revision m="add xxx"
	@test -n "$(m)" || (echo "用法: make revision m=\"描述\"" && exit 1)
	$(UV) run alembic revision --autogenerate -m "$(m)"

.PHONY: reindex
reindex: ## 从 raw_data 重建全部投影
	$(UV) run meridian reindex

.PHONY: seed
seed: ## 灌入演示数据（需 MERIDIAN_DEMO_SEED_ENABLED=true 和自定义口令）
	$(UV) run python scripts/seed.py

.PHONY: backup
backup: ## PostgreSQL dump (BACKUP_DIR, DATABASE_URL)
	bash scripts/backup.sh

# --- 测试与检查 -------------------------------------------------------------

.PHONY: test
test: ## 运行全部测试
	$(UV) run pytest

.PHONY: test-unit
test-unit: ## 只跑单元测试（无需数据库）
	$(UV) run pytest -m unit

.PHONY: test-integration
test-integration: ## 只跑集成测试（需要 PostgreSQL）
	$(UV) run pytest -m integration

.PHONY: test-dav
test-dav: ## 只跑 DAV 协议测试
	$(UV) run pytest -m dav

.PHONY: cov
cov: ## 覆盖率报告
	$(UV) run pytest --cov --cov-report=term-missing --cov-report=html --cov-report=json

.PHONY: cov-check
cov-check: ## 覆盖率报告并检查 formats/resources 门槛
	$(UV) run pytest --cov --cov-report=term-missing --cov-report=json
	$(UV) run python scripts/check-coverage.py

.PHONY: lint
lint: ## ruff 检查（不修改文件）
	$(UV) run ruff check .
	$(UV) run ruff format --check .

.PHONY: fmt
fmt: ## ruff 格式化并自动修复
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

.PHONY: types
types: ## mypy 类型检查
	$(UV) run mypy

.PHONY: check
check: lint types test ## 提交前的完整检查

# --- 前端 -------------------------------------------------------------------

.PHONY: build-web
build-web: ## 构建前端到 src/meridian/web/dist
	cd frontend && npm run build

.PHONY: lint-web
lint-web: ## 前端类型检查与 lint
	cd frontend && npm run typecheck && npm run lint

.PHONY: test-web
test-web: ## 前端单元与组件测试（Vitest）
	cd frontend && npm run test

.PHONY: e2e
e2e: ## 端到端测试（Playwright，需要后端与数据库已起）
	cd frontend && npm run test:e2e

.PHONY: gen-types
gen-types: ## 从 OpenAPI 生成前端 TypeScript 类型
	bash scripts/gen-api-types.sh

# --- 部署 -------------------------------------------------------------------

.PHONY: docker
docker: ## 构建生产镜像（带版本戳）
	@tag=$$(git describe --tags --abbrev=0 2>/dev/null || true); \
	if [ -n "$$tag" ]; then \
	  version="$$tag"; \
	  offset=$$(git rev-list --count "$$tag..HEAD" 2>/dev/null || echo 0); \
	else \
	  version=dev; \
	  offset=0; \
	fi; \
	commit=$$(git rev-parse HEAD 2>/dev/null || true); \
	docker build -t meridian:latest \
		--build-arg VERSION="$$version" \
		--build-arg COMMIT_ID="$$commit" \
		--build-arg COMMIT_OFFSET="$$offset" \
		--build-arg GIT_COMMIT="$$commit" \
		--build-arg BUILD_TIME="$$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
		.

.PHONY: clean
clean: ## 清理缓存与构建产物
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	rm -rf src/meridian/web/dist frontend/dist
	find . -type d -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
