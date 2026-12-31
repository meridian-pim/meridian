import { api, type Page } from '@/api/client'
import type { components } from '@/api/generated/schema'

export type EventOccurrenceOut = components['schemas']['EventOccurrenceOut']
export type EventOut = components['schemas']['EventOut']
export type EventCreateIn = components['schemas']['EventCreateIn']
export type EventPatchIn = components['schemas']['EventPatchIn']
export type RecurrenceScope = components['schemas']['RecurrenceScopeIn']
export type CalendarWriteOut = components['schemas']['CalendarWriteOut']
export type ResourceWriteOut = components['schemas']['ResourceWriteOut']
export type ResourceAckOut = components['schemas']['ResourceAckOut']
export type TimeType = components['schemas']['TimeTypeIn']
export type AlarmComplexity = components['schemas']['AlarmComplexityOut']
export type RecurrenceSplitOut = components['schemas']['RecurrenceSplitOut']
export type OverlayClearIn = components['schemas']['OverlayClearIn']

export interface EventListParams {
  project_id?: number
  start: string
  end: string
  calendars?: string[]
  tags_any?: string[]
  q?: string
  priority?: components['schemas']['PriorityBandIn'][]
  cursor?: string
  limit?: number
}

export function isRecurrenceSplit(out: CalendarWriteOut): out is RecurrenceSplitOut {
  return typeof out === 'object' && out !== null && 'original' in out && 'created' in out
}

export async function fetchEventOccurrences(
  params: EventListParams,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<EventOccurrenceOut[]> {
  const items: EventOccurrenceOut[] = []
  let cursor: string | undefined = params.cursor
  for (;;) {
    const page = await api.get<Page<EventOccurrenceOut>>('/events', {
      query: {
        start: params.start,
        end: params.end,
        calendars: params.calendars,
        project_id: params.project_id,
        tags_any: params.tags_any,
        q: params.q,
        priority: params.priority,
        cursor,
        limit: params.limit ?? 200,
      },
      signal,
      networkOnly: networkOnly || !!params.project_id,
    })
    items.push(...page.items)
    if (!page.next_cursor) break
    cursor = page.next_cursor
  }
  return items
}

export function eventResourcePath(id: number | string): string {
  return `/events/${encodeURIComponent(String(id))}`
}

export function fetchEvent(
  id: number | string,
  signal?: AbortSignal,
  networkOnly = false,
): Promise<EventOut> {
  return api.get<EventOut>(eventResourcePath(id), { signal, networkOnly })
}

export function createEvent(body: EventCreateIn): Promise<ResourceWriteOut> {
  return api.post<ResourceWriteOut>('/events', body)
}

export function patchEvent(
  id: number | string,
  body: EventPatchIn,
  etag: string,
): Promise<CalendarWriteOut> {
  return api.patch<CalendarWriteOut>(eventResourcePath(id), body, { ifMatch: etag })
}

export function deleteEvent(
  id: number | string,
  etag: string,
  options: { scope?: RecurrenceScope; recurrenceId?: string | null } = {},
): Promise<ResourceWriteOut | undefined> {
  return api.delete<ResourceWriteOut | undefined>(eventResourcePath(id), {
    ifMatch: etag,
    query: {
      scope: options.scope,
      recurrence_id: options.recurrenceId ?? undefined,
    },
  })
}

export function copyEvent(id: number | string, to: number): Promise<ResourceWriteOut> {
  return api.post<ResourceWriteOut>(`${eventResourcePath(id)}/copy`, undefined, { query: { to } })
}

export function restoreDeletedEvent(id: number | string): Promise<ResourceAckOut> {
  return api.post<ResourceAckOut>(`/trash/event/${encodeURIComponent(String(id))}/restore`)
}

export function clearEventOverlay(
  id: number | string,
  body?: OverlayClearIn | null,
): Promise<void> {
  return api.post<void>(`${eventResourcePath(id)}/overlay/clear`, body ?? null)
}
