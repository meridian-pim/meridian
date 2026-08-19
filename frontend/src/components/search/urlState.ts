import type { SearchKind } from '@/api/search'

export const SEARCH_KINDS: readonly SearchKind[] = ['event', 'task', 'contact']

export interface SearchUrlState {
  q: string
  kinds: SearchKind[]
  tags: string[]
}

function firstQueryValue(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (Array.isArray(value) && typeof value[0] === 'string') return value[0]
  return null
}

function allQueryValues(value: unknown): string[] {
  if (typeof value === 'string') return value ? [value] : []
  if (!Array.isArray(value)) return []
  return value.filter((item): item is string => typeof item === 'string' && item.length > 0)
}

export function isSearchKind(value: string): value is SearchKind {
  return value === 'event' || value === 'task' || value === 'contact'
}

export function parseSearchQuery(query: Record<string, unknown>): SearchUrlState {
  const kinds = allQueryValues(query.kind).filter(isSearchKind)
  const uniqueKinds: SearchKind[] = []
  const seen = new Set<SearchKind>()
  for (const kind of kinds) {
    if (seen.has(kind)) continue
    seen.add(kind)
    uniqueKinds.push(kind)
  }
  const tags: string[] = []
  const tagSeen = new Set<string>()
  for (const tag of allQueryValues(query.tag)) {
    const name = tag.trim()
    if (!name || tagSeen.has(name)) continue
    tagSeen.add(name)
    tags.push(name)
  }
  return {
    q: (firstQueryValue(query.q) ?? '').trim(),
    kinds: uniqueKinds,
    tags,
  }
}

export function serializeSearchQuery(state: SearchUrlState): Record<string, string | string[]> {
  const query: Record<string, string | string[]> = {}
  if (state.q) query.q = state.q
  if (state.kinds.length > 0 && state.kinds.length < SEARCH_KINDS.length) {
    query.kind = [...state.kinds]
  }
  if (state.tags.length > 0) query.tag = [...state.tags]
  return query
}
