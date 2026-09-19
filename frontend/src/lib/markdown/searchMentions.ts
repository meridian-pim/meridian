import { fetchSearch } from '@/api/search'

export type MarkdownMentionHint = {
  label: string
  insert: string
}

/** 与 SmartTextInput 同一套搜索：事件/待办/联系人，不含集合。 */
export async function searchMarkdownMentions(
  query: string,
  signal?: AbortSignal,
): Promise<MarkdownMentionHint[]> {
  const result = await fetchSearch(
    {
      q: query.trim() || undefined,
      kinds: ['event', 'task', 'contact'],
      limit: 12,
    },
    signal,
  )
  const seen = new Set<string>()
  const items: MarkdownMentionHint[] = []
  for (const item of result.items) {
    if (item.kind !== 'event' && item.kind !== 'task' && item.kind !== 'contact') continue
    const key = `${item.kind}:${item.collection_id}:${item.id}`
    if (seen.has(key)) continue
    seen.add(key)
    const label = item.summary?.trim() || `${item.kind}.${item.collection_id}.${item.id}`
    items.push({
      label,
      insert: `@${label} (${item.kind}.${item.collection_id}.${item.id}) `,
    })
    if (items.length >= 12) break
  }
  return items
}
