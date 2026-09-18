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
  start: string
  end: string
  calendars?: string[]
  tags_any?: string[]
  cursor?: string
  limit?: number
}

export function isRecurrenceSplit(out: CalendarWriteOut): out is RecurrenceSplitOut {
  return typeof out === 'object' && out !== null && 'original' in out && 'created' in out
}

export async function fetchEventOccurrences(
  params: EventListParams,
  signal?: AbortSignal,
): Promise<EventOccurrenceOut[]> {
  const items: EventOccurrenceOut[] = []
  let cursor: string | undefined = params.cursor
  for (;;) {
    const page = await api.get<Page<EventOccurrenceOut>>('/events', {
      query: {
        start: params.start,
        end: params.end,
        calendars: params.calendars,
        tags_any: params.tags_any,
        cursor,
        limit: params.limit ?? 200,
      },
      signal,
    })
    items.push(...page.items)
    if (!page.next_cursor) break
    cursor = page.next_cursor
  }
  return items
}

export function fetchEvent(id: number | string, signal?: AbortSignal): Promise<EventOut> {
  return api.get<EventOut>(`/events/${id}`, { signal })
}

export function createEvent(body: EventCreateIn): Promise<ResourceWriteOut> {
  return api.post<ResourceWriteOut>('/events', body)
}

export function patchEvent(
  id: number | string,
  body: EventPatchIn,
  etag: string,
): Promise<CalendarWriteOut> {
  return api.patch<CalendarWriteOut>(`/events/${id}`, body, { ifMatch: etag })
}

export function deleteEvent(
  id: number | string,
  etag: string,
  options: { scope?: RecurrenceScope; recurrenceId?: string | null } = {},
): Promise<ResourceWriteOut | undefined> {
  return api.delete<ResourceWriteOut | undefined>(`/events/${id}`, {
    ifMatch: etag,
    query: {
      scope: options.scope,
      recurrence_id: options.recurrenceId ?? undefined,
    },
  })
}

export function copyEvent(id: number | string, to: number): Promise<ResourceWriteOut> {
  return api.post<ResourceWriteOut>(`/events/${id}/copy`, undefined, { query: { to } })
}

export function restoreDeletedEvent(id: number | string): Promise<ResourceAckOut> {
  return api.post<ResourceAckOut>(`/trash/event/${id}/restore`)
}

export function clearEventOverlay(
  id: number | string,
  body?: OverlayClearIn | null,
): Promise<void> {
  return api.post<void>(`/events/${id}/overlay/clear`, body ?? null)
}
