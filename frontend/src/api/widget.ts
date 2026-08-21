import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type WidgetToday = components['schemas']['WidgetTodayOut']

export function fetchWidgetToday(input: {
  days?: number
  sections?: string
  signal?: AbortSignal
} = {}): Promise<WidgetToday> {
  const { days, sections, signal } = input
  return api.get<WidgetToday>('/widget/today', {
    query: { days, sections },
    signal,
  })
}

export function createWidgetSession(token: string): Promise<unknown> {
  return api.post('/widget/session', { token })
}
