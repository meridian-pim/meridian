#!/usr/bin/env bash
# 从后端 OpenAPI 生成前端 TypeScript 类型。
#
# REST 的类型不手写 —— 见 docs/06-conventions.md 第 4 节。
# 直接从应用对象导出 OpenAPI，不需要后端在跑，也不连数据库，所以 CI 里可以校验
# 「生成物是否与后端同步」。
set -euo pipefail

OUT="frontend/src/api/generated/schema.d.ts"
SPEC="$(mktemp -t meridian-openapi-XXXXXX.json)"
trap 'rm -f "${SPEC}"' EXIT

uv run python scripts/dump-openapi.py "${SPEC}"

mkdir -p "$(dirname "${OUT}")"

# 版本写死：CI 会重新生成再和提交的产物 diff，不锁版本的话上游一发新版、
# 输出格式一变，这条检查就会莫名其妙变红。
#
# 用 npx 而不是装进 devDependencies：openapi-typescript 至今仍声明
# `peerDependencies.typescript: ^5.x`，而本项目用 TypeScript 6，装进去会
# ERESOLVE。它只是个构建期 CLI，不进运行时依赖树反而更干净。
npx --yes openapi-typescript@7.13.0 "${SPEC}" --output "${OUT}"

echo "已生成 ${OUT}"
