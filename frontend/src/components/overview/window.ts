import { parseDate } from '@internationalized/date'

/** 按 IANA 时区把 Date 格式化成 `YYYY-MM-DD`。 */
export function formatYmdInZone(date: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date)
  const year = parts.find((part) => part.type === 'year')?.value
  const month = parts.find((part) => part.type === 'month')?.value
  const day = parts.find((part) => part.type === 'day')?.value
  if (!year || !month || !day) return date.toISOString().slice(0, 10)
  return `${year}-${month}-${day}`
}

export function todayInZone(timeZone: string, now: Date = new Date()): string {
  return formatYmdInZone(now, timeZone)
}

export function addDaysYmd(ymd: string, days: number): string {
  return parseDate(ymd).add({ days }).toString()
}

/** `[ymd 00:00, ymd+days 00:00)` in `timeZone`, as UTC ISO strings. */
export function dayBoundsIso(ymd: string, timeZone: string, days = 1): { start: string; end: string } {
  const startDate = parseDate(ymd)
  const endDate = startDate.add({ days })
  return {
    start: startDate.toDate(timeZone).toISOString(),
    end: endDate.toDate(timeZone).toISOString(),
  }
}

export function eventDayKey(iso: string, isAllDay: boolean, timeZone: string): string {
  if (isAllDay) {
    const match = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    if (match?.[1]) return match[1]
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    const fallback = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    return fallback?.[1] ?? iso.slice(0, 10)
  }
  return formatYmdInZone(date, timeZone)
}
