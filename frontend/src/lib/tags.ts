/**
 * 与后端 `domain.tags.schemas` 对齐：归一化名、末尾 #tag、目录色查找。
 * 权威存储仍是 CATEGORIES。
 */

const TRAILING_TAG = /\s+#([^\s#]+)$/
const ONLY_TAG = /^#([^\s#]+)$/

/**
 * 对齐 `domain.tags.schemas.normalize_tag_name`：
 * `"-".join(raw.strip().split()).casefold()`。
 * ponytail: JS 没有 casefold，只补 ß→ss；其它字母走 toLowerCase。
 */
function casefold(value: string): string {
  return value.replaceAll('\u00DF', 'ss').replaceAll('\u1E9E', 'ss').toLowerCase()
}

export function normalizeTagName(raw: string): string {
  return casefold(raw.trim().split(/\s+/).filter(Boolean).join('-'))
}

/** 按标签目录顺序排列名称；目录外的新标签保持原相对顺序并排在末尾。 */
export function orderTagNames(names: readonly string[], orderedNames: readonly string[]): string[] {
  const rank = new Map<string, number>()
  for (const [index, name] of orderedNames.entries()) {
    const normalized = normalizeTagName(name)
    if (normalized && !rank.has(normalized)) rank.set(normalized, index)
  }

  return [...names].sort((left, right) => {
    const leftRank = rank.get(normalizeTagName(left))
    const rightRank = rank.get(normalizeTagName(right))
    if (leftRank === undefined && rightRank === undefined) return 0
    if (leftRank === undefined) return 1
    if (rightRank === undefined) return -1
    return leftRank - rightRank
  })
}

export function tagUsageTotal(counts: { event: number; task: number; contact: number }): number {
  return counts.event + counts.task + counts.contact
}

export function rewriteEstimate(
  source: { counts: { event: number; task: number; contact: number } },
  target?: { counts: { event: number; task: number; contact: number } } | null,
): number {
  return tagUsageTotal(source.counts) + (target ? tagUsageTotal(target.counts) : 0)
}

/** 目标归一化名已是另一条目录行 → 后端会静默合并。显示名大小写变化不是合并。 */
export function findMergeTarget<T extends { name: string }>(
  tags: readonly T[],
  sourceName: string,
  newDisplay: string,
): T | undefined {
  const next = normalizeTagName(newDisplay)
  if (!next || next === sourceName) return undefined
  return tags.find((tag) => tag.name === next)
}

const TAG_HEX = /^#[0-9a-fA-F]{6}$/

/** 目录里的合法色；`null` / 非 `#RRGGBB` 都当成没色。 */
export function isTagHexColor(value: string | null | undefined): value is string {
  return typeof value === 'string' && TAG_HEX.test(value)
}

export function buildTagColorMap(
  tags: readonly { name: string; color: string | null }[],
): ReadonlyMap<string, string> {
  const map = new Map<string, string>()
  for (const tag of tags) {
    if (!isTagHexColor(tag.color)) continue
    map.set(normalizeTagName(tag.name), tag.color)
  }
  return map
}

export function lookupTagColor(
  colors: ReadonlyMap<string, string>,
  name: string,
): string | undefined {
  return colors.get(normalizeTagName(name))
}

/** 详情徽章：有色才上色，没色走原来的 secondary。 */
export function tagBadgeStyle(color: string | undefined): Record<string, string> | undefined {
  if (!color) return undefined
  return {
    color,
    backgroundColor: `color-mix(in oklch, ${color} 16%, transparent)`,
  }
}

/** 日历条上的多色指示；跳过没色的，避免透明色块。 */
export function visibleTagColors(
  names: readonly string[],
  colors: ReadonlyMap<string, string>,
): string[] {
  const out: string[] = []
  for (const name of names) {
    const color = lookupTagColor(colors, name)
    if (!color) continue
    out.push(color)
  }
  return out
}

/** 只解析出现在字符串末尾连续段的 #tag，避免把正文里的 `#1` 误当标签。 */
export function extractHashtags(text: string): { text: string; tags: string[] } {
  let remaining = text.trimEnd()
  const tags: string[] = []
  while (remaining) {
    const trailing = TRAILING_TAG.exec(remaining)
    if (trailing?.[1]) {
      tags.push(trailing[1])
      remaining = remaining.slice(0, trailing.index).trimEnd()
      continue
    }
    const only = ONLY_TAG.exec(remaining)
    if (only?.[1]) {
      tags.push(only[1])
      remaining = ''
      break
    }
    break
  }
  tags.reverse()
  return { text: remaining, tags }
}
