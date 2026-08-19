import type { EventPatchIn, RecurrenceScope, TimeType } from '@/api/events'
import { reminderPatchField, type AlarmComplexity } from '@/lib/reminder'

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
  reminderDirty: boolean
  reminderMinutes: number | null
  alarmComplexity: AlarmComplexity
  scope: RecurrenceScope
  recurrenceId: string | null
}

/**
 * 只把改过的字段放进 PATCH。`reminder_minutes` 仅在用户动过控件、
 * 且不是改「仅此次」、且不是 complex 闹钟时出现。
 */
export function buildEventPatch(input: EventPatchInput): EventPatchIn {
  const body: EventPatchIn = { scope: input.scope }
  if (input.summary !== undefined) body.summary = input.summary
  if (input.description !== undefined) body.description = input.description
  if (input.location !== undefined) body.location = input.location
  if (input.status !== undefined) body.status = input.status
  if (input.timeType !== undefined) body.time_type = input.timeType
  if (input.dtstart !== undefined) body.dtstart = input.dtstart
  if (input.dtend !== undefined) body.dtend = input.dtend
  if (input.tzid !== undefined) body.tzid = input.tzid
  if (input.rrule !== undefined) body.rrule = input.rrule
  if (input.categories !== undefined) body.categories = input.categories
  if (input.calendarId !== undefined) body.calendar_id = input.calendarId
  if (input.recurrenceId && input.scope !== 'all') body.recurrence_id = input.recurrenceId

  const reminderAllowed = input.scope !== 'this'
  Object.assign(
    body,
    reminderPatchField(
      reminderAllowed && input.reminderDirty,
      input.reminderMinutes,
      input.alarmComplexity,
    ),
  )
  return body
}

export function fcRangeToTimeFields(
  start: string,
  end: string,
  allDay: boolean,
  tzid: string,
): Pick<EventPatchIn, 'dtstart' | 'dtend' | 'time_type' | 'tzid'> {
  if (allDay) {
    return {
      dtstart: start.slice(0, 10),
      dtend: end.slice(0, 10),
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
