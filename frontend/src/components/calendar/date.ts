import type { CalendarViewName } from './types'

/** 按 IANA 时区把 Date 格式化成 URL 用的 `YYYY-MM-DD`。 */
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
  if (!year || !month || !day) {
    return date.toISOString().slice(0, 10)
  }
  return `${year}-${month}-${day}`
}

export const DEFAULT_CALENDAR_VIEW: CalendarViewName = 'week'

const YMD = /^(\d{4})-(\d{2})-(\d{2})$/

export function isCalendarView(value: unknown): value is CalendarViewName {
  return value === 'month' || value === 'week' || value === 'day' || value === 'agenda'
}

export function parseCalendarView(value: unknown): CalendarViewName {
  const raw = Array.isArray(value) ? value[0] : value
  return isCalendarView(raw) ? raw : DEFAULT_CALENDAR_VIEW
}

export function parseCalendarDate(value: unknown): string | null {
  const raw = Array.isArray(value) ? value[0] : value
  if (typeof raw !== 'string' || !YMD.test(raw)) return null
  return raw
}

export function todayInZone(timeZone: string, now: Date = new Date()): string {
  return formatYmdInZone(now, timeZone)
}

/**
 * 日历 URL 状态。`date` 是锚点日（docs/11 §9.7），`eventId` 来自 query `id`，
 * 与待办页同形，供搜索结果深链到具体事件。
 */
export interface CalendarUrlState {
  view: CalendarViewName
  date: string
  eventId: number | null
}

export interface CalendarQuery {
  view: CalendarViewName
  date: string
  id?: string
}

/** 非法 id 返回 null，不抛。与 `parseCalendarDate` 同一策略。 */
export function parseCalendarEventId(value: unknown): number | null {
  const raw = Array.isArray(value) ? value[0] : value
  if (typeof raw === 'number') {
    if (!Number.isInteger(raw) || raw <= 0) return null
    return raw
  }
  if (typeof raw !== 'string' || !/^[1-9]\d*$/.test(raw)) return null
  const n = Number(raw)
  if (!Number.isSafeInteger(n)) return null
  return n
}

export function parseCalendarQuery(
  query: { view?: unknown; date?: unknown; id?: unknown },
  timeZone: string,
  now?: Date,
): CalendarUrlState {
  return {
    view: parseCalendarView(query.view),
    date: parseCalendarDate(query.date) ?? todayInZone(timeZone, now),
    eventId: parseCalendarEventId(query.id),
  }
}

/** 视图组件不要自己拼 query string；一律走这里（docs/11 9.7）。 */
export function calendarQuery(
  view: CalendarViewName,
  date: string,
  eventId: number | null = null,
): CalendarQuery {
  if (eventId == null) return { view, date }
  return { view, date, id: String(eventId) }
}

/**
 * `date` 是锚点日，不是区间起点。切换视图时沿用 URL 里已有的 date，
 * 不要把 FullCalendar `getDate()`（翻页后是区间起点）写回去。
 */
export function resolveUrlDate(input: {
  previousView: CalendarViewName
  nextView: CalendarViewName
  urlDate: string
  fcDate: Date
  timeZone: string
}): string {
  if (input.previousView !== input.nextView) return input.urlDate
  return formatYmdInZone(input.fcDate, input.timeZone)
}

/**
 * 首次 datesSet 时 getDate() 在周视图是周一，若写回 URL 会丢掉锚点。
 * 之后翻页才用 getDate()；切视图走 `resolveUrlDate`。
 */
export function resolveUrlDateFromDatesSet(input: {
  isInitial: boolean
  previousView: CalendarViewName
  nextView: CalendarViewName
  urlDate: string
  fcDate: Date
  timeZone: string
}): string {
  if (input.isInitial) return input.urlDate
  return resolveUrlDate(input)
}

export function addDaysYmd(ymd: string, days: number): string {
  const match = YMD.exec(ymd)
  if (!match) return ymd
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const next = new Date(Date.UTC(year, month - 1, day + days))
  const y = next.getUTCFullYear()
  const m = String(next.getUTCMonth() + 1).padStart(2, '0')
  const d = String(next.getUTCDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}
