import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventOccurrenceOut } from '@/api/events'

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

export function occurrenceToCalendarEvent(
  occ: EventOccurrenceOut,
  collection: Collection | undefined,
  options?: { highlighted?: boolean },
): CalendarEvent {
  const readOnly = collection ? isReadonlyCollection(collection) : false
  return {
    id: occurrenceEventId(occ),
    title: occ.summary ?? '',
    start: occ.instance_start,
    end: occ.instance_end,
    allDay: occ.is_all_day,
    color: occ.collection_color ?? collection?.color ?? undefined,
    calendarId: String(occ.collection_id),
    readOnly,
    cancelled: occ.status?.toUpperCase() === 'CANCELLED',
    hasReminder: occ.has_alarms,
    highlighted: options?.highlighted === true,
  }
}
