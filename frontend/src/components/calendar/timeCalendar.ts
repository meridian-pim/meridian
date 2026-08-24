import { fetchTimeRecords, type TimeRecordOut } from '@/api/time'
import { tagsFromDescription } from '@/lib/timeTags'

import type { CalendarEvent } from './types'

const TIME_ID_PREFIX = 'time:'

export function timeCalendarEventId(record: Pick<TimeRecordOut, 'id'>): string {
  return `${TIME_ID_PREFIX}${record.id}`
}

export function parseTimeCalendarEventId(eventId: string): { resourceId: number } | null {
  if (!eventId.startsWith(TIME_ID_PREFIX)) return null
  const resourceId = Number(eventId.slice(TIME_ID_PREFIX.length))
  return Number.isFinite(resourceId) ? { resourceId } : null
}

/** started_at → start；ended_at 为空则 end 取当前时刻（FC 需要终点，条长不会自动更新）。 */
export function timeRecordToCalendarEvent(record: TimeRecordOut): CalendarEvent {
  const running = record.ended_at == null
  return {
    id: timeCalendarEventId(record),
    title: record.description || record.linked_summary || '',
    start: record.started_at,
    end: record.ended_at ?? new Date().toISOString(),
    allDay: false,
    calendarId: String(record.id),
    readOnly: true,
    kind: 'time',
    running,
    tags: tagsFromDescription(record.description),
  }
}

export async function fetchTimeRecordsInWindow(
  window: { start: string; end: string },
  signal?: AbortSignal,
): Promise<TimeRecordOut[]> {
  return fetchTimeRecords({ start: window.start, end: window.end }, signal)
}
