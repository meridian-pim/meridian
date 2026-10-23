import type { Collection } from '@/api/collections'
import {
  isRecurrenceSplit,
  type CalendarWriteOut,
  type EventOccurrenceOut,
  type EventPatchIn,
  type RecurrenceScope,
  type TimeType,
} from '@/api/events'
import { reminderPatchField, type AlarmComplexity } from '@/lib/reminder'
import type { AlarmSpec } from '@/lib/alarms'

import { addDaysYmd, eventDayKey } from './date'
import { exclusiveEndToInclusive, inclusiveEndToExclusive, dateTimeLocalToOffsetIso } from './eventTime'
import { occurrenceToCalendarEvent } from './occurrence'

export interface EventPatchInput {
  summary?: string
  description?: string | null
  location?: string | null
  status?: string | null
  timeType?: TimeType | null
  dtstart?: string
  dtend?: string | null
  tzid?: string | null
  rrule?: string | null
  categories?: string[]
  calendarId?: number | null
  priority?: number | null
  reminderDirty: boolean
  reminderMinutes: number | null
  alarms?: AlarmSpec[]
  alarmComplexity: AlarmComplexity
  scope: RecurrenceScope
  recurrenceId: string | null
}

/**
 * 只把改过的字段放进 PATCH。`reminder_minutes` 仅在用户动过控件、
 * 且范围不是「仅此次」、且不是 complex 闹钟时出现。
 * 「仅此次」写在 override 上，详情 GET 读的是 master，提醒改动必须走此次及以后 / 全部。
 */
export function buildEventPatch(input: EventPatchInput): EventPatchIn {
  const body: EventPatchIn = { scope: input.scope }
  if (input.summary !== undefined) body.summary = input.summary
  if (input.description !== undefined) body.description = input.description
  if (input.location !== undefined) body.location = input.location
  if (input.status !== undefined) body.status = input.status
  if (input.priority !== undefined) body.priority = input.priority
  if (input.timeType !== undefined) body.time_type = input.timeType
  if (input.dtstart !== undefined) body.dtstart = input.dtstart
  if (input.dtend !== undefined) body.dtend = input.dtend
  if (input.tzid !== undefined) body.tzid = input.tzid
  if (input.rrule !== undefined) body.rrule = input.rrule
  if (input.categories !== undefined) body.categories = input.categories
  if (input.calendarId !== undefined) body.calendar_id = input.calendarId
  if (input.recurrenceId && input.scope !== 'all') body.recurrence_id = input.recurrenceId

  const reminderAllowed = input.scope !== 'this'
  if (reminderAllowed && input.reminderDirty && input.alarms !== undefined) {
    body.alarms = input.alarms
  } else {
    Object.assign(
      body,
      reminderPatchField(
        reminderAllowed && input.reminderDirty,
        input.reminderMinutes,
        input.alarmComplexity,
      ),
    )
  }
  return body
}

export function fcRangeToTimeFields(
  start: string,
  end: string,
  allDay: boolean,
  tzid: string,
): Pick<EventPatchIn, 'dtstart' | 'dtend' | 'time_type' | 'tzid'> {
  if (allDay) {
    const startYmd = eventDayKey(start, true, tzid)
    const endYmd = eventDayKey(end, true, tzid)
    return {
      dtstart: startYmd,
      dtend: endYmd > startYmd ? endYmd : addDaysYmd(startYmd, 1),
      time_type: 'date',
      tzid: null,
    }
  }
  return {
    dtstart: start,
    dtend: end,
    time_type: 'zoned',
    tzid,
  }
}

/** 表单开始/结束 → FullCalendar select（全天 end 为开区间次日）。 */
export function formTimesToFcSelect(
  start: string,
  end: string,
  allDay: boolean,
  timeZone: string,
): { start: string; end: string; allDay: boolean } | null {
  if (!start || !end) return null
  if (allDay) {
    const startYmd = start.slice(0, 10)
    const endYmd = end.slice(0, 10)
    if (!/^\d{4}-\d{2}-\d{2}$/.test(startYmd) || !/^\d{4}-\d{2}-\d{2}$/.test(endYmd)) return null
    return {
      start: startYmd,
      end: inclusiveEndToExclusive(endYmd, true),
      allDay: true,
    }
  }
  if (start.length < 16 || end.length < 16) return null
  return {
    start: dateTimeLocalToOffsetIso(start.slice(0, 16), timeZone),
    end: dateTimeLocalToOffsetIso(end.slice(0, 16), timeZone),
    allDay: false,
  }
}

/** FullCalendar 选区 → 表单开始/结束。全天把开区间 DTEND 收成闭区间日期。 */
export function fcRangeToFormTimes(
  start: string,
  end: string,
  allDay: boolean,
  timeZone: string,
): { start: string; end: string } {
  if (!allDay) {
    return { start: start.slice(0, 16), end: end.slice(0, 16) }
  }
  const startYmd = eventDayKey(start, true, timeZone)
  const endYmd = eventDayKey(end, true, timeZone)
  return {
    start: startYmd,
    end: exclusiveEndToInclusive(endYmd, true, startYmd),
  }
}

export function timeFieldsFromOccurrence(
  occ: EventOccurrenceOut,
  collection: Collection | undefined,
  timeZone: string,
): Pick<EventPatchIn, 'dtstart' | 'dtend' | 'time_type' | 'tzid'> {
  const mapped = occurrenceToCalendarEvent(occ, collection, timeZone)
  return fcRangeToTimeFields(
    mapped.start,
    mapped.end ?? mapped.start,
    mapped.allDay === true,
    timeZone,
  )
}

export function undoTargetFromWrite(
  write: CalendarWriteOut,
  occId: number | string,
  scope: RecurrenceScope,
  recurrenceId: string | null,
): { id: number | string; etag: string; scope: RecurrenceScope; recurrenceId: string | null } {
  if (isRecurrenceSplit(write)) {
    return { id: write.created.id, etag: write.created.etag, scope: 'all', recurrenceId: null }
  }
  return { id: occId, etag: write.etag, scope, recurrenceId }
}
