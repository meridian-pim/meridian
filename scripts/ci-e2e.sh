#!/usr/bin/env bash
# 仅在 CI 的独立 PostgreSQL service 上运行，每个项目使用全新的数据库和测试账号。
set -euo pipefail
cd "$(dirname "$0")/.."
test "${GITHUB_ACTIONS:-}" = true
test "$DATABASE_URL" = 'postgresql+asyncpg://meridian:meridian@127.0.0.1:5432/meridian_test'
project=$1
args=()
case "$project" in
  chromium|mobile) browser=chromium ;;
  offline) browser=chromium; project=chromium; args=(e2e/offline.spec.ts); export E2E_OFFLINE_PRODUCTION=1 ;;
  firefox|webkit) browser=$project; export E2E_ALL_BROWSERS=1 ;;
  *) exit 2 ;;
esac

uv sync --locked --all-groups
(
  cd frontend
  npm ci
  npx playwright install --with-deps "$browser"
  npm run build-only -- --outDir ../src/meridian/web/dist --emptyOutDir
)
uv run meridian migrate
# 所有浏览器请求均来自同一个 CI IP，真实后端仍启用限流，但提高专用数据库的额度。
uv run meridian config set auth.rate_limit_per_minute 6000
test "$(uv run meridian config get auth.rate_limit_per_minute)" = 6000
uv run meridian create-user --username e2e --password e2e-password --tzid Asia/Shanghai --admin
export E2E_BASE_URL=http://127.0.0.1:8000 E2E_NO_SERVER=1
uv run meridian serve --host 127.0.0.1 --port 8000 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in {1..60}; do
  kill -0 "$server"
  if curl -fs --max-time 2 "$E2E_BASE_URL/ready" >/dev/null; then break; fi
  sleep 1
done
curl -fsS --max-time 2 "$E2E_BASE_URL/ready" >/dev/null
cd frontend
# Node 负责生成“今天”的测试数据，需要与浏览器和测试账号使用同一时区。
TZ=Asia/Shanghai npx playwright test --project="$project" "${args[@]}"
