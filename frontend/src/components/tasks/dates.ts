import type { TimeType } from '@/api/events'
import { dateTimeLocalToOffsetIso } from '@/components/calendar/eventTime'
import { toIsoDate } from '@/lib/naturalDate'

/** 全天到期用日历日（ISO 前缀）；带时刻的用本地日。 */
export function calendarDateKey(iso: string | null | undefined, isAllDay: boolean): string | null {
  if (!iso) return null
  if (isAllDay) {
    const match = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    if (match?.[1]) return match[1]
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    const fallback = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    return fallback?.[1] ?? null
  }
  return toIsoDate(date)
}

export function todayKey(now: Date = new Date()): string {
  return toIsoDate(now)
}

export function overdueWindowStart(now: Date = new Date()): string {
  const start = new Date(now.getTime())
  start.setDate(start.getDate() - 365)
  return start.toISOString()
}

export function isCompletedStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'COMPLETED'
}

export function isCancelledStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'CANCELLED'
}

/** 表单日期/时刻 → PATCH 值：全天写 YYYY-MM-DD；定时写带偏移 ISO。 */
export function taskDateValueForPatch(
  formValue: string | null | undefined,
  allDay: boolean,
  tzid: string,
): string | null {
  if (!formValue) return null
  if (allDay) {
    const match = /^(\d{4}-\d{2}-\d{2})/.exec(formValue)
    return match?.[1] ?? null
  }
  return dateTimeLocalToOffsetIso(formValue, tzid)
}

/** 表单只改日历日：全天写 date；带时刻的拼回原钟点，不把 datetime 打成全天。 */
export function dueValueForPatch(
  dateKey: string | null,
  originalIso: string | null | undefined,
  timeType: string | null | undefined,
): { due: string | null; time_type?: TimeType } {
  if (dateKey == null) return { due: null }
  const raw = originalIso ?? ''
  const tIndex = raw.indexOf('T')
  if (!timeType || timeType === 'date' || tIndex < 0) {
    return { due: dateKey, time_type: 'date' }
  }
  return { due: dateKey + raw.slice(tIndex), time_type: timeType as TimeType }
}

export function startValueForPatch(
  formValue: string | null | undefined,
  allDay: boolean,
  tzid: string,
): string | null {
  return taskDateValueForPatch(formValue, allDay, tzid)
}
