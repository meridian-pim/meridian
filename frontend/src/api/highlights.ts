import { api, type Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type HighlightOccurrenceOut = components['schemas']['HighlightOccurrenceOut']
export type HighlightListPage = components['schemas']['PageOut_HighlightOccurrenceOut_']
export type HighlightListQuery = operations['list_highlights_api_v1_highlights_get']['parameters']['query']

export function fetchHighlights(
  query: HighlightListQuery,
  signal?: AbortSignal,
): Promise<Page<HighlightOccurrenceOut>> {
  return api.get<HighlightListPage>('/highlights', { query, signal }).then((page) => ({
    items: page.items,
    next_cursor: page.next_cursor ?? null,
  }))
}
