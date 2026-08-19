/**
 * 与后端 `domain.tags.schemas` 对齐：归一化名 + 只解析末尾连续 #tag。
 * 权威存储仍是 CATEGORIES；这里只服务输入侧。
 */

const TRAILING_TAG = /\s+#([^\s#]+)$/
const ONLY_TAG = /^#([^\s#]+)$/

export function normalizeTagName(raw: string): string {
  return raw.trim().split(/\s+/).filter(Boolean).join('-').toLowerCase()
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
