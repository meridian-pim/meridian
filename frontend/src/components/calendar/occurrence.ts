import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventOccurrenceOut, EventOut } from '@/api/events'
import { eventDayKey } from '@/lib/datetime'

import type { CalendarEvent } from './types'

const OCCURRENCE_ID_SEP = '::'

export function occurrenceEventId(occ: Pick<EventOccurrenceOut, 'id' | 'recurrence_id'>): string {
  return occ.recurrence_id ? `${occ.id}${OCCURRENCE_ID_SEP}${occ.recurrence_id}` : String(occ.id)
}

export function parseOccurrenceEventId(eventId: string): {
  resourceId: number
  recurrenceId: string | null
} {
  const sep = eventId.indexOf(OCCURRENCE_ID_SEP)
  if (sep === -1) return { resourceId: Number(eventId), recurrenceId: null }
  return {
    resourceId: Number(eventId.slice(0, sep)),
    recurrenceId: eventId.slice(sep + OCCURRENCE_ID_SEP.length) || null,
  }
}

export function isOccurrenceCompleted(
  occ: Pick<EventOccurrenceOut, 'status' | 'percent_complete'>,
): boolean {
  return occ.status?.toUpperCase() === 'COMPLETED' || occ.percent_complete === 100
}

/** 计时事件：现在落在 [start, end)。全天「今天」不算进行中。 */
export function isTimedEventLive(
  allDay: boolean,
  start: Date | null | undefined,
  end: Date | null | undefined,
  now: Date,
): boolean {
  if (allDay || !start || !end) return false
  const t = now.getTime()
  const startMs = start.getTime()
  const endMs = end.getTime()
  if (endMs <= startMs) return false
  return startMs <= t && t < endMs
}

export function occurrenceToCalendarEvent(
  occ: EventOccurrenceOut,
  collection: Collection | undefined,
  timeZone: string,
  options?: { highlighted?: boolean },
): CalendarEvent {
  const readOnly = collection ? isReadonlyCollection(collection) : true
  const start = occ.is_all_day
    ? eventDayKey(occ.instance_start, true, timeZone)
    : occ.instance_start
  const end = occ.instance_end
    ? occ.is_all_day
      ? eventDayKey(occ.instance_end, true, timeZone)
      : occ.instance_end
    : undefined
  return {
    id: occurrenceEventId(occ),
    title: occ.summary ?? '',
    start,
    end,
    allDay: occ.is_all_day,
    color: occ.collection_color ?? collection?.color ?? undefined,
    calendarId: String(occ.collection_id),
    calendarName: occ.collection_name ?? collection?.name ?? undefined,
    readOnly,
    status: occ.status,
    cancelled: occ.status?.toUpperCase() === 'CANCELLED',
    completed: isOccurrenceCompleted(occ),
    hasReminder: occ.has_alarms,
    highlighted: options?.highlighted === true,
    tags: [...occ.tags],
    location: occ.location ?? undefined,
  }
}

export function eventToOccurrence(event: EventOut): EventOccurrenceOut {
  const start = event.dtstart ?? ''
  const end = event.dtend ?? start
  return {
    id: event.id,
    uid: event.uid,
    collection_id: event.collection_id,
    recurrence_id: null,
    instance_start: start,
    instance_end: end,
    summary: event.summary,
    status: event.status,
    tags: [...event.tags],
    etag: event.etag,
    location: event.location,
    time_type: event.time_type,
    is_all_day: event.time_type === 'date',
    tzid: event.tzid,
    is_recurring: event.is_recurring,
    has_alarms: event.alarm_complexity !== 'none',
    due: null,
    priority: event.priority,
    percent_complete: null,
    collection_name: null,
    collection_color: null,
  }
}
