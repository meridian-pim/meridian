import { parseDate } from '@internationalized/date'

import { formatYmdInZone, todayInZone } from '@/lib/datetime'
import { isPriorityBand, PRIORITY_BANDS, type PriorityBand } from '@/components/tasks/priority'

import type { CalendarViewName } from './types'

export {
  addDaysYmd,
  eventDayKey,
  formatCivilDateLabel,
  formatYmdInZone,
  todayInZone,
} from '@/lib/datetime'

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
  // URL 里的 2 月 30 日会被浏览器自动滚到 3 月，先校验实际日历日期。
  try {
    return parseDate(raw).toString() === raw ? raw : null
  } catch {
    return null
  }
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
  [key: string]: string | undefined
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
  eventId: number | string | null = null,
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

/** 列表视图快速筛选。用 `cals`/`tag`，避免与深链 overlay 的 `calendar` 冲突。 */
export interface CalendarAgendaFilters {
  calendarIds: number[]
  tags: string[]
  q: string
  priorities: PriorityBand[]
}

function uniqueSortedInts(values: string[]): number[] {
  const seen = new Set<number>()
  const out: number[] = []
  for (const raw of values) {
    const n = Number(raw)
    if (!Number.isInteger(n) || n <= 0 || seen.has(n)) continue
    seen.add(n)
    out.push(n)
  }
  return out.sort((a, b) => a - b)
}

function uniqueSortedTags(values: string[]): string[] {
  const seen = new Set<string>()
  const out: string[] = []
  for (const raw of values) {
    const tag = raw.trim()
    if (!tag || seen.has(tag)) continue
    seen.add(tag)
    out.push(tag)
  }
  return out.sort((a, b) => a.localeCompare(b))
}

export function parseAgendaFilters(query: Record<string, unknown>): CalendarAgendaFilters {
  const all = (value: unknown): string[] => {
    if (typeof value === 'string') return value ? [value] : []
    if (!Array.isArray(value)) return []
    return value.filter((item): item is string => typeof item === 'string' && item.length > 0)
  }
  return {
    calendarIds: uniqueSortedInts(all(query.cals)),
    tags: uniqueSortedTags(all(query.tag)),
    q: (typeof query.q === 'string' ? query.q : Array.isArray(query.q) ? query.q[0] : '') || '',
    priorities: PRIORITY_BANDS.filter((band) =>
      all(query.priority).some((value) => isPriorityBand(value) && value === band),
    ),
  }
}

export function agendaFilterQuery(
  calendarIds: number[],
  tags: string[],
  q = '',
  priorities: PriorityBand[] = [],
): Record<string, string | string[] | undefined> {
  return {
    cals: calendarIds.length > 0 ? calendarIds.map(String) : undefined,
    tag: tags.length > 0 ? uniqueSortedTags(tags) : undefined,
    q: q.trim() || undefined,
    priority: priorities.length > 0 ? [...priorities] : undefined,
  }
}

/** ISO day of week (1=Mon … 7=Sun) for civil `YYYY-MM-DD`. */
function isoDayOfWeek(ymd: string): number {
  const [year, month, day] = ymd.split('-').map(Number) as [number, number, number]
  const jsDow = new Date(Date.UTC(year, month - 1, day)).getUTCDay()
  return jsDow === 0 ? 7 : jsDow
}

/** Start of the week containing `ymd`, aligned to ISO `weekStart` (1=Mon … 7=Sun). */
function startOfWeekYmd(ymd: string, weekStart: number): string {
  const offset = (isoDayOfWeek(ymd) - weekStart + 7) % 7
  return parseDate(ymd).subtract({ days: offset }).toString()
}

/**
 * 1-based week index within the anchor date's month. Weeks count from the first
 * `weekStart`-aligned week that touches the month (may begin in the prior month).
 */
export function weekOfMonth(
  ymd: string,
  weekStart: number,
): { year: number; month: number; week: number } {
  const anchor = parseDate(ymd)
  const monthStart = parseDate(`${anchor.year}-${String(anchor.month).padStart(2, '0')}-01`)
  const firstWeekStart = parseDate(startOfWeekYmd(monthStart.toString(), weekStart))
  const anchorWeekStart = parseDate(startOfWeekYmd(ymd, weekStart))
  const week = Math.floor(anchorWeekStart.compare(firstWeekStart) / 7) + 1
  return { year: anchor.year, month: anchor.month, week }
}
