#!/usr/bin/env bash
# 仅在可信主线的手动发布任务中运行。构建和运行容器的任务没有发布权限。
set -euo pipefail

tag=$MERIDIAN_RELEASE_TAG
[[ $GITHUB_ACTIONS == true && $GITHUB_REF == refs/heads/main ]]
[[ $GITHUB_REPOSITORY == meridian-pim/meridian && $IMAGE == ghcr.io/meridian-pim/meridian ]]
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+-rc\.[1-9][0-9]*$ ]]
test "$(git rev-parse --verify "refs/tags/$tag^{commit}")" = "$GITHUB_SHA"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export DOCKER_CONFIG="$work/docker"
mkdir -p "$DOCKER_CONFIG" "$work/assets"
# 包括草稿，禁止重跑已完成的发布。查询失败不能当作无发布。
gh api --paginate "repos/$GITHUB_REPOSITORY/releases?per_page=100" --jq '.[].tag_name' > "$work/releases"
if grep -Fxq "$tag" "$work/releases"; then
  echo "该版本已有 Release 或草稿，请先核对现有产物。" >&2
  exit 1
fi

for arch in amd64 arm64; do
  archive="meridian-$tag-linux-$arch.tar.gz"
  gh run download "$GITHUB_RUN_ID" --name "image-$arch" --dir "$work/$arch"
  mv "$work/$arch/$archive" "$work/assets/"
  docker image load --input "$work/assets/$archive"
  # 两份离线归档均使用完整版本标签，加载下一份之前固定当前平台的镜像。
  ref="$IMAGE:$tag"
  test "$(docker image inspect "$ref" --format '{{.Os}}/{{.Architecture}}')" = "linux/$arch"
  test "$(docker image inspect "$ref" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$GITHUB_SHA"
  test "$(docker image inspect "$ref" --format '{{index .Config.Labels "org.opencontainers.image.version"}}')" = "$tag"
  docker tag "$ref" "$IMAGE:$tag-$arch"
  docker image rm "$ref"
done

# 同一 RC 的局部失败可能只留下架构标签，没有对应 Release。拒绝覆盖，
# 只有包本身明确不存在时才允许首次创建，鉴权、网络或分页失败均中止。
package=orgs/meridian-pim/packages/container/meridian
if gh api --include "$package" > "$work/package"; then
  gh api --paginate "$package/versions?per_page=100" \
    --jq '.[].metadata.container.tags[]' > "$work/tags"
  for candidate in "$tag" "$tag-amd64" "$tag-arm64"; do
    if grep -Fxq "$candidate" "$work/tags"; then
      echo "GHCR 已有 $candidate，拒绝覆盖。请核对上次运行的产物。" >&2
      exit 1
    fi
  done
elif ! grep -qE '^HTTP/[^ ]+ 404 ' "$work/package" ||
     ! grep -qF 'Package not found' "$work/package"; then
  echo '无法确认 GHCR 包状态，已中止发布。' >&2
  exit 1
fi

printf '%s' "$GH_TOKEN" | docker login ghcr.io --username "$GITHUB_ACTOR" --password-stdin
declare -A digests
for arch in amd64 arm64; do
  docker push --platform "linux/$arch" "$IMAGE:$tag-$arch" | tee "$work/push-$arch"
  digest=$(awk '$2 == "digest:" { print $3 }' "$work/push-$arch")
  [[ $digest =~ ^sha256:[a-f0-9]{64}$ ]]
  digests[$arch]=$digest
done

# 用刚刚推送的不可变摘要合并平台清单，避免并发修改平台标签影响结果。
docker buildx imagetools create --tag "$IMAGE:$tag" \
  "$IMAGE@${digests[amd64]}" "$IMAGE@${digests[arm64]}"
docker buildx imagetools inspect "$IMAGE:$tag" | tee "$work/index"
index=$(awk '$1 == "Digest:" { print $2 }' "$work/index")
[[ $index =~ ^sha256:[a-f0-9]{64}$ ]]
docker buildx imagetools inspect "$IMAGE@$index" --raw | jq -e \
  --arg amd "${digests[amd64]}" --arg arm "${digests[arm64]}" '
    (.manifests | length) == 2 and
    any(.manifests[]; .platform.os == "linux" and .platform.architecture == "amd64" and .digest == $amd) and
    any(.manifests[]; .platform.os == "linux" and .platform.architecture == "arm64" and .digest == $arm)'
docker logout ghcr.io

# 新建的 GHCR 包默认私有。无论可见性如何，都附上可公开下载且可校验的相同镜像。
cp "docs/release/$tag.md" "$work/notes.md"
{
  echo
  echo '## 镜像与校验 / Images and checksums'
  echo
  printf -- '- Git commit \x60%s\x60\n' "$GITHUB_SHA"
  printf -- '- OCI index \x60%s@%s\x60\n' "$IMAGE" "$index"
  for arch in amd64 arm64; do
    printf -- '- linux/%s \x60%s\x60\n' "$arch" "${digests[$arch]}"
  done
  echo
  echo '从下方下载与机器架构匹配的归档和 SHA256SUMS，在同一目录校验并导入。'
  echo 'Download the matching archive and SHA256SUMS from Assets. Verify and load them in the same directory.'
  echo
  echo '~~~sh'
  echo 'sha256sum -c --ignore-missing SHA256SUMS'
  printf 'docker load -i meridian-%s-linux-amd64.tar.gz  # ARM64 users: replace amd64 with arm64\n' "$tag"
  echo '~~~'
} >> "$work/notes.md"
(cd "$work/assets" && sha256sum ./*.tar.gz > SHA256SUMS)
gh release create "$tag" --verify-tag --prerelease --latest=false \
  --title "Meridian $tag" --notes-file "$work/notes.md" "$work/assets/"*
