import { fromDate, parseDateTime, toZoned } from '@internationalized/date'

import { addDaysYmd, formatYmdInZone } from './date'

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

export function isoToDateTimeLocal(iso: string, timeZone: string): string {
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(iso)) return iso
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso.slice(0, 16)
  const zoned = fromDate(date, timeZone)
  return `${zoned.year}-${pad2(zoned.month)}-${pad2(zoned.day)}T${pad2(zoned.hour)}:${pad2(zoned.minute)}`
}

export function isoToDateInput(iso: string, timeZone: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso.slice(0, 10)
  return formatYmdInZone(date, timeZone)
}

export function dateTimeLocalToIso(local: string, timeZone: string): string {
  const value = local.length >= 16 ? local.slice(0, 16) : local
  const dt = parseDateTime(value)
  return toZoned(dt, timeZone).toDate().toISOString()
}

/** 同一瞬间：把 datetime-local 墙钟从 fromTzid 换算到 toTzid。 */
export function convertDateTimeLocalBetweenZones(
  local: string,
  fromTzid: string,
  toTzid: string,
): string {
  if (!local || fromTzid === toTzid) return local
  const value = local.length >= 16 ? local.slice(0, 16) : local
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return local
  return isoToDateTimeLocal(dateTimeLocalToIso(value, fromTzid), toTzid)
}

const FORM_DATE = /^(\d{4}-\d{2}-\d{2})/
const FORM_TIME = /^\d{4}-\d{2}-\d{2}T(\d{2}:\d{2})/

export function datePartOfFormTime(value: string): string {
  return FORM_DATE.exec(value)?.[1] ?? ''
}

export function timePartOfFormTime(value: string): string | null {
  return FORM_TIME.exec(value)?.[1] ?? null
}

/** 全天 DTEND 是排他的；表单里显示最后一天（含）。 */
export function exclusiveEndToInclusive(end: string, allDay: boolean): string {
  if (!allDay) return end
  const ymd = end.slice(0, 10)
  return addDaysYmd(ymd, -1)
}

export function inclusiveEndToExclusive(end: string, allDay: boolean): string {
  if (!allDay) return end
  return addDaysYmd(end.slice(0, 10), 1)
}

export interface EventFormTimedClock {
  start: string
  end: string
}

const DEFAULT_TIMED_CLOCK: EventFormTimedClock = { start: '09:00', end: '10:00' }

/**
 * 切换全天时把开始/结束改成当前 input type 能显示的格式。
 * 全天用 `YYYY-MM-DD`；定时用 `YYYY-MM-DDTHH:mm`（默认 09:00–10:00，或调用方记下的钟点）。
 */
export function eventFormTimesForAllDay(
  start: string,
  end: string,
  allDay: boolean,
  timedClock: EventFormTimedClock = DEFAULT_TIMED_CLOCK,
): { start: string; end: string } {
  if (allDay) {
    const startDate = datePartOfFormTime(start)
    const endDate = datePartOfFormTime(end) || startDate
    return { start: startDate, end: endDate }
  }
  const startDate = datePartOfFormTime(start)
  const endDate = datePartOfFormTime(end) || startDate
  if (!startDate) return { start: '', end: '' }
  const startTime = timePartOfFormTime(start) ?? timedClock.start
  const endTime = timePartOfFormTime(end) ?? timedClock.end
  return {
    start: `${startDate}T${startTime}`,
    end: `${endDate}T${endTime}`,
  }
}

export function formatEventWhen(
  startIso: string,
  endIso: string | null,
  allDay: boolean,
  timeZone: string,
  locale: string,
): string {
  if (allDay) {
    const start = isoToDateInput(startIso, timeZone)
    const endInclusive = endIso ? exclusiveEndToInclusive(endIso, true) : start
    const fmt = new Intl.DateTimeFormat(locale, {
      timeZone,
      dateStyle: 'medium',
    })
    const startLabel = fmt.format(new Date(`${start}T12:00:00Z`))
    if (!endIso || endInclusive === start) return startLabel
    return `${startLabel} – ${fmt.format(new Date(`${endInclusive}T12:00:00Z`))}`
  }
  const fmt = new Intl.DateTimeFormat(locale, {
    timeZone,
    dateStyle: 'medium',
    timeStyle: 'short',
    hour12: false,
  })
  const start = new Date(startIso)
  const end = endIso ? new Date(endIso) : null
  if (!end || Number.isNaN(end.getTime())) return fmt.format(start)
  return `${fmt.format(start)} – ${fmt.format(end)}`
}
