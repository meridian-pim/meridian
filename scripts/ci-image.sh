#!/usr/bin/env bash
# 在原生架构 runner 上验证镜像及独立 PostgreSQL 部署。
set -euo pipefail

cd "$(dirname "$0")/.."
commit=$(git rev-parse HEAD)
image="meridian:ci-${commit:0:12}"
version=dev
build_time=1970-01-01T00:00:00Z
if [[ -n ${MERIDIAN_RELEASE_TAG:-} ]]; then
  image="meridian:release-${commit:0:12}"
  version=$MERIDIAN_RELEASE_TAG
  if [[ ! $version =~ ^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-rc\.(0|[1-9][0-9]*))?$ ]]; then
    echo "无效的发布标签: $version" >&2
    exit 1
  fi
  if [[ $(git rev-parse --verify "refs/tags/$version^{commit}" 2>/dev/null) != "$commit" ]]; then
    echo "发布标签 $version 不指向当前提交" >&2
    exit 1
  fi
  build_time=${MERIDIAN_BUILD_TIME:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}
  if [[ ! $build_time =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] ||
     [[ $(date -u -d "$build_time" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null) != "$build_time" ]]; then
    echo "无效的 UTC 构建时间: $build_time" >&2
    exit 1
  fi
fi
work_dir=$(mktemp -d)
suffix="$(basename "$work_dir" | tr '[:upper:]._' '[:lower:]--')"
network="meridian-smoke-$suffix"
database="meridian-db-$suffix"
app="meridian-app-$suffix"
cleanup() {
  docker rm -fv "$app" "$database" >/dev/null 2>&1 || true
  docker network rm "$network" >/dev/null 2>&1 || true
  rm -rf "$work_dir"
}
trap cleanup EXIT

docker build --iidfile "$work_dir/image-id" \
  --build-arg NODE_IMAGE='node:22-bookworm-slim@sha256:83f487e0a63425e5b4d146fb5e5be574bcbe1b7b843d3ebafdd95eaf7767a7e5' \
  --build-arg PYTHON_IMAGE='python:3.13-slim@sha256:9d2e5553305c7c7b0097999bb17187c69b921ccd6bc9d40e4bb5ebe652c00285' \
  --build-arg UV_IMAGE='ghcr.io/astral-sh/uv:0.12.10@sha256:2bb3ebca0a796a155094a27773d290c4b074572e6107f171d88d086682fd2500' \
  --build-arg NPM_CONFIG_REGISTRY=https://registry.npmjs.org \
  --build-arg UV_DEFAULT_INDEX=https://pypi.org/simple \
  --build-arg VERSION="$version" --build-arg COMMIT_ID="$commit" \
  --build-arg COMMIT_OFFSET=0 --build-arg GIT_COMMIT="$commit" \
  --build-arg BUILD_TIME="$build_time" \
  --label org.opencontainers.image.source=https://github.com/meridian-pim/meridian \
  --label "org.opencontainers.image.revision=$commit" \
  --label "org.opencontainers.image.version=$version" -t "$image" .

image=$(cat "$work_dir/image-id")
if [[ ! $image =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "构建返回的镜像 ID 无效: $image" >&2
  exit 1
fi

tar -cf - scripts/check-image-licenses.py docs/release/license-text-sha256.json \
  docs/release/python-dependency-licenses.json docs/release/npm-dependency-licenses.json \
  frontend/npm-license-overrides frontend/vditor-licenses LICENSE NOTICE THIRD-PARTY-NOTICES.md \
  | docker run --rm -i --network none --read-only --tmpfs /audit:uid=1001,gid=1001,mode=0700 \
    --entrypoint sh "$image" -ec 'tar -xf - -C /audit && exec python /audit/scripts/check-image-licenses.py'

test "$(docker image inspect "$image" --format '{{.Config.User}}')" = meridian
docker run --rm --read-only --tmpfs /tmp --security-opt no-new-privileges --entrypoint python "$image" -c 'import os; assert os.getuid() == 1001'
docker run --rm --entrypoint test "$image" -f /app/src/meridian/web/dist/index.html
docker run --rm --entrypoint python --env "EXPECTED_COMMIT=$commit" --env "EXPECTED_VERSION=$version" --env "EXPECTED_TIME=$build_time" "$image" -c \
  'import os; from meridian.domain.app_settings import build_info; from meridian.domain.app_settings.version_info import get_version_info; info = get_version_info(); assert build_info.COMMIT_ID == build_info.GIT_COMMIT == info.commit_id == os.environ["EXPECTED_COMMIT"]; assert build_info.VERSION == info.version == os.environ["EXPECTED_VERSION"]; assert build_info.COMMIT_OFFSET == info.commit_offset == 0; assert build_info.BUILD_TIME == os.environ["EXPECTED_TIME"]'
test "$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.source"}}')" = https://github.com/meridian-pim/meridian
test "$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$commit"
test "$(docker image inspect "$image" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "$version"

export APP_SECRET=00000000000000000000000000000000 POSTGRES_PASSWORD=example DATABASE_URL=postgresql+asyncpg://example:example@db.example.invalid:5432/meridian
cp docker-compose.yml docker-compose.postgres.yml "$work_dir/"
printf 'APP_SECRET=%s\nDATABASE_URL=%s\nPOSTGRES_PASSWORD=%s\n' "$APP_SECRET" "$DATABASE_URL" "$POSTGRES_PASSWORD" > "$work_dir/.env"
docker compose --project-directory "$work_dir" -f "$work_dir/docker-compose.yml" -f "$work_dir/docker-compose.postgres.yml" config --quiet
docker compose --project-directory "$work_dir" -f "$work_dir/docker-compose.yml" config --format json \
  | docker run --rm -i --network none --read-only --entrypoint python "$image" -c '
import json, sys
service = json.load(sys.stdin)["services"]["meridian"]
assert service["read_only"] is True
assert "no-new-privileges:true" in service["security_opt"]
assert service["ports"] and all(port.get("host_ip") == "127.0.0.1" for port in service["ports"])
assert "/ready" in " ".join(service["healthcheck"]["test"])'

docker network create "$network" >/dev/null
docker run -d --name "$database" --network "$network" --network-alias postgres \
  -e POSTGRES_USER=meridian -e POSTGRES_PASSWORD=meridian -e POSTGRES_DB=meridian \
  'postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73' >/dev/null
for n in $(seq 1 60); do
  docker exec "$database" pg_isready -h 127.0.0.1 -U meridian -d meridian >/dev/null 2>&1 && break
  sleep 2
done
if ! docker exec "$database" pg_isready -h 127.0.0.1 -U meridian -d meridian; then
  docker logs "$database" >&2
  exit 1
fi
export APP_SECRET=00000000000000000000000000000000 DATABASE_URL=postgresql+asyncpg://meridian:meridian@postgres:5432/meridian
docker run --rm --network "$network" -e APP_SECRET -e DATABASE_URL --entrypoint meridian "$image" migrate
docker run -d --name "$app" --network "$network" --read-only --tmpfs /tmp --security-opt no-new-privileges -e APP_SECRET -e DATABASE_URL "$image" >/dev/null
for n in $(seq 1 60); do
  docker exec "$app" python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=2)' >/dev/null 2>&1 && break
  sleep 2
done
if ! docker exec "$app" python -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/ready", timeout=2)'; then
  docker logs "$app" >&2
  exit 1
fi
docker exec -i "$app" python - <<'PY'
import json
from time import sleep
from urllib.request import Request, urlopen

url = "http://127.0.0.1:8000/api/v1/setup"
with urlopen(url, timeout=5) as response:
    assert json.load(response)["needs_setup"], "空库应要求首次设置"
data = json.dumps({"username": "smoke", "password": "smoke-password-123"}).encode()
with urlopen(Request(url, data=data, headers={"Content-Type": "application/json"}), timeout=5) as response:
    assert json.load(response)["user"]["is_admin"], "首次设置应创建管理员"
for _ in range(20):
    with urlopen(url, timeout=5) as response:
        if not json.load(response)["needs_setup"]:
            break
    sleep(0.25)
else:
    raise SystemExit("首次设置完成后仍要求初始化")
PY
if [[ ${GITHUB_ACTIONS:-} == true && -n ${MERIDIAN_RELEASE_TAG:-} ]]; then
  printf 'image_id=%s\n' "$image" >> "${GITHUB_OUTPUT:?GITHUB_OUTPUT 未设置}"
fi
