import type { TimeRecordOut } from '@/api/time'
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

// 工时以自身的编号和时间段定位，关联摘要仅供展示。
export function timeRecordToCalendarEvent(record: TimeRecordOut, now = new Date()): CalendarEvent {
  const running = record.ended_at == null
  return {
    id: timeCalendarEventId(record),
    title: record.description || record.linked_summary || '',
    start: record.started_at,
    end: record.ended_at ?? now.toISOString(),
    allDay: false,
    linkedTitle: record.linked_summary ?? undefined,
    readOnly: true,
    kind: 'time',
    running,
    tags: tagsFromDescription(record.description),
  }
}
