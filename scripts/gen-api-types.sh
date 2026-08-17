#!/usr/bin/env bash
# 从后端 OpenAPI 生成前端 TypeScript 类型。
#
# REST 的类型不手写 —— 见 docs/06-conventions.md 第 4 节。
# 需要后端正在运行（make dev-api）。
set -euo pipefail

BACKEND="${MERIDIAN_BACKEND:-http://localhost:8000}"
OUT="frontend/src/api/generated/schema.d.ts"

if ! curl -sf "${BACKEND}/health" >/dev/null; then
  echo "后端未运行（${BACKEND}）。先执行 make dev-api。" >&2
  exit 1
fi

mkdir -p "$(dirname "${OUT}")"

npx --yes openapi-typescript "${BACKEND}/api/openapi.json" --output "${OUT}"

echo "已生成 ${OUT}"
