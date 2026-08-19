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
