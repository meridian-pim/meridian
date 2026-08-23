import { api } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type SearchOut = components['schemas']['SearchOut']
export type SearchHitOut = components['schemas']['SearchHitOut']
export type SearchKind = components['schemas']['ResourceKind']
export type SearchQuery = NonNullable<
  operations['search_api_v1_search_get']['parameters']['query']
>

export function fetchSearch(query: SearchQuery, signal?: AbortSignal): Promise<SearchOut> {
  return api.get<SearchOut>('/search', { query, signal })
}
