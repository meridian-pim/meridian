import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventOccurrenceOut, EventOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { addDaysYmd, dayBoundsIso, eventDayKey } from '@/lib/datetime'

import type { CalendarEvent } from './types'

const OCCURRENCE_ID_SEP = '::'

interface OccurrenceTiming {
  instance_start: string | null
  instance_end: string | null
  due: string | null
  is_all_day: boolean
  time_type: string | null
}

/** occurrence 的有效瞬间区间；全天项的区间按用户本地日期计算。 */
export interface CalendarOccurrenceRange {
  start: number
  end: number
  allDay: boolean
}

/** 按用户日历时区把事件或待办 occurrence 转成可比较的瞬间区间。 */
export function calendarOccurrenceRange(
  occurrence: Pick<
    EventOccurrenceOut | TaskOccurrenceOut,
    'instance_start' | 'instance_end' | 'due' | 'is_all_day' | 'time_type' | 'recurrence_id'
  >,
  timeZone: string,
): CalendarOccurrenceRange | null {
  const timing: OccurrenceTiming = occurrence
  const startValue = timing.instance_start ?? timing.due
  if (!startValue) return null

  const hasTimedTimeType =
    timing.time_type === 'floating' || timing.time_type === 'zoned' || timing.time_type === 'utc'
  const allDay =
    timing.is_all_day ||
    timing.time_type === 'date' ||
    (!hasTimedTimeType && timing.instance_start === null)
  if (allDay) {
    const startDay = eventDayKey(startValue, true, timeZone)
    const startBounds = dayBoundsIso(startDay, timeZone)
    const start = Date.parse(startBounds.start)
    const inclusiveTaskDue = occurrence.recurrence_id === null ? timing.due : null
    const endDay = inclusiveTaskDue
      ? addDaysYmd(eventDayKey(inclusiveTaskDue, true, timeZone), 1)
      : timing.instance_end
        ? eventDayKey(timing.instance_end, true, timeZone)
        : addDaysYmd(startDay, 1)
    const endBounds = dayBoundsIso(endDay, timeZone)
    const resolvedEnd = Date.parse(endBounds.start)
    return {
      start,
      end:
        Number.isFinite(resolvedEnd) && resolvedEnd > start
          ? resolvedEnd
          : Date.parse(startBounds.end),
      allDay: true,
    }
  }

  const start = Date.parse(startValue)
  const end = Date.parse(timing.instance_end ?? timing.due ?? startValue)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null
  return { start, end, allDay: false }
}

/** 为详情关联项取数：定时 occurrence 前后各扩一小时，全天 occurrence 只取开始日。 */
export function relatedOccurrenceWindow(
  occurrence: Pick<
    EventOccurrenceOut | TaskOccurrenceOut,
    'instance_start' | 'instance_end' | 'due' | 'is_all_day' | 'time_type' | 'recurrence_id'
  >,
  timeZone: string,
): { start: string; end: string } | null {
  const range = calendarOccurrenceRange(occurrence, timeZone)
  if (!range) return null
  if (range.allDay) {
    const startValue = occurrence.instance_start ?? occurrence.due
    if (!startValue) return null
    const day = eventDayKey(startValue, true, timeZone)
    return dayBoundsIso(day, timeZone)
  }
  const extension = 60 * 60 * 1000
  return {
    start: new Date(range.start - extension).toISOString(),
    end: new Date(range.end + extension).toISOString(),
  }
}

/** 判断两个事件区间是否相交；点状定时项落在区间内时算重叠，边界相接不算。 */
export function occurrenceRangesOverlap(
  left: Pick<CalendarOccurrenceRange, 'start' | 'end'> | null,
  right: Pick<CalendarOccurrenceRange, 'start' | 'end'> | null,
): boolean {
  if (left == null || right == null) return false

  const leftIsPoint = left.start === left.end
  const rightIsPoint = right.start === right.end
  if (leftIsPoint && rightIsPoint) return left.start === right.start
  if (leftIsPoint) return right.start <= left.start && left.start < right.end
  if (rightIsPoint) return left.start <= right.start && right.start < left.end
  return left.start < right.end && right.start < left.end
}

export function occurrenceEventId(occ: Pick<EventOccurrenceOut, 'id' | 'recurrence_id'>): string {
  return occ.recurrence_id ? `${occ.id}${OCCURRENCE_ID_SEP}${occ.recurrence_id}` : String(occ.id)
}

export function parseOccurrenceEventId(eventId: string): {
  resourceId: number | string
  recurrenceId: string | null
} {
  const sep = eventId.indexOf(OCCURRENCE_ID_SEP)
  const head = sep === -1 ? eventId : eventId.slice(0, sep)
  const recurrenceId = sep === -1 ? null : eventId.slice(sep + OCCURRENCE_ID_SEP.length) || null
  if (head.startsWith('uid:')) return { resourceId: head, recurrenceId }
  const n = Number(head)
  return {
    resourceId: Number.isFinite(n) ? n : head,
    recurrenceId,
  }
}

export function isOverlayAddId(id: number | string): boolean {
  return typeof id === 'string' && id.startsWith('uid:')
}

export function isOverlayMarked(overlay: EventOccurrenceOut['overlay'] | undefined): boolean {
  return overlay === 'patch' || overlay === 'add'
}

/** 当前用户日历列表里的 occurrence（含源只读）可走覆盖层编辑。 */
export function canOverlayEdit(
  occ: Pick<EventOccurrenceOut, 'id' | 'overlay'> | null,
  collection: Collection | undefined,
): boolean {
  if (!occ) return false
  if (occ.overlay === 'add' || isOverlayAddId(occ.id)) return true
  return collection != null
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
    overlay: occ.overlay,
    overlayHidden: occ.overlay_hidden === true,
    status: occ.status,
    cancelled: occ.status?.toUpperCase() === 'CANCELLED',
    completed: isOccurrenceCompleted(occ),
    hasReminder: occ.has_alarms,
    highlighted: options?.highlighted === true,
    tags: [...occ.tags],
    location: occ.location ?? undefined,
    previewResourceId: occ.is_recurring || occ.recurrence_id ? undefined : occ.id,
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
    overlay: 'none',
    overlay_hidden: false,
  }
}
