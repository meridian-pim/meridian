import { api, type Page } from '@/api/client'
import type { components, operations } from '@/api/generated/schema'

export type HighlightOccurrenceOut = components['schemas']['HighlightOccurrenceOut']
export type HighlightListPage = components['schemas']['PageOut_HighlightOccurrenceOut_']
export type HighlightListQuery =
  operations['list_highlights_api_v1_highlights_get']['parameters']['query']
export type HighlightSettings = components['schemas']['HighlightSettingsOut']
export type HighlightSettingsValues = components['schemas']['HighlightSettingsValues']
export type HighlightTemplateKind = keyof HighlightSettingsValues['templates']

export function fetchHighlights(
  query: HighlightListQuery,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<Page<HighlightOccurrenceOut>> {
  return api.get<HighlightListPage>('/highlights', { query, signal, networkOnly }).then((page) => ({
    items: page.items,
    next_cursor: page.next_cursor ?? null,
  }))
}

/** 读取当前用户的 Highlights 窗口、模板和模板变量。 */
export function fetchHighlightSettings(signal?: AbortSignal): Promise<HighlightSettings> {
  return api.get<HighlightSettings>('/highlights/settings', { signal })
}

/** 保存当前用户的 Highlights 窗口与模板。 */
export function updateHighlightSettings(
  settings: HighlightSettingsValues,
): Promise<HighlightSettings> {
  return api.put<HighlightSettings>('/highlights/settings', settings)
}
