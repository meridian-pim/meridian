import { parseDate } from '@internationalized/date'

/**
 * 把 `users.week_start`（ISO 1=周一 … 7=周日）转成 FullCalendar `firstDay`
 * （0=周日 … 6=周六）。见 docs/11-ui-design.md 11.4a。
 *
 * 日历与设置页共用，不要在组件里就地转换。非法值回落到周一
 * （与后端默认 `week_start = 1` 一致）。
 */
export function weekStartToFirstDay(weekStart: number): number {
  if (weekStart === 7) return 0
  if (weekStart >= 1 && weekStart <= 6) return weekStart
  return 1
}

// 一个日历视图会连续处理大量同一时区的实例。只保留最近的格式器，避免按时区无限累积。
let lastYmdFormatter: Intl.DateTimeFormat | undefined
let lastYmdZone: string | undefined

/** 按 IANA 时区把 Date 格式化成 `YYYY-MM-DD`。 */
export function formatYmdInZone(date: Date, timeZone: string): string {
  if (!lastYmdFormatter || lastYmdZone !== timeZone) {
    lastYmdFormatter = new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
    lastYmdZone = timeZone
  }
  const parts = lastYmdFormatter.formatToParts(date)
  const year = parts.find((part) => part.type === 'year')?.value
  const month = parts.find((part) => part.type === 'month')?.value
  const day = parts.find((part) => part.type === 'day')?.value
  if (!year || !month || !day) return date.toISOString().slice(0, 10)
  return `${year}-${month}-${day}`
}

export function todayInZone(timeZone: string, now: Date = new Date()): string {
  return formatYmdInZone(now, timeZone)
}

/** True when the board's served civil date is no longer "today" in `timeZone`. */
export function shouldRefreshForNewDay(
  servedDate: string,
  timeZone: string,
  now: Date = new Date(),
): boolean {
  return servedDate !== todayInZone(timeZone, now)
}

export function addDaysYmd(ymd: string, days: number): string {
  return parseDate(ymd).add({ days }).toString()
}

/** `YYYY-MM-DD` → 短日期；非当前年的日期会附带年份，且不随浏览器时区错日。 */
export function formatCivilDateLabel(
  ymd: string,
  locale: string,
  timeZone = 'UTC',
  options: { weekday?: Intl.DateTimeFormatOptions['weekday'] } = {},
): string {
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (!/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return ymd
  const [year, month, day] = ymd.split('-').map(Number) as [number, number, number]
  const currentYear = Number(formatYmdInZone(new Date(), timeZone).slice(0, 4))
  return new Intl.DateTimeFormat(locale, {
    ...(options.weekday ? { weekday: options.weekday } : {}),
    month: 'short',
    day: 'numeric',
    ...(year === currentYear ? {} : { year: 'numeric' as const }),
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(year, month - 1, day, 12)))
}

/** 按用户时区格式化时间戳；仅在年份不是当前年时显示年份。 */
export function formatDateTimeLabel(
  value: string,
  locale: string,
  timeZone: string,
  includeTime = true,
): string {
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return formatCivilDateLabel(value, locale, timeZone)
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const year = Number(new Intl.DateTimeFormat('en', { year: 'numeric', timeZone }).format(date))
  const currentYear = Number(formatYmdInZone(new Date(), timeZone).slice(0, 4))
  return new Intl.DateTimeFormat(locale, {
    month: 'short',
    day: 'numeric',
    ...(year === currentYear ? {} : { year: 'numeric' as const }),
    ...(includeTime ? { hour: '2-digit' as const, minute: '2-digit' as const } : {}),
    timeZone,
  }).format(date)
}

/** `[ymd 00:00, ymd+days 00:00)` in `timeZone`, as UTC ISO strings. */
export function dayBoundsIso(
  ymd: string,
  timeZone: string,
  days = 1,
): { start: string; end: string } {
  const startDate = parseDate(ymd)
  const endDate = startDate.add({ days })
  return {
    start: startDate.toDate(timeZone).toISOString(),
    end: endDate.toDate(timeZone).toISOString(),
  }
}

export function eventDayKey(iso: string, isAllDay: boolean, timeZone: string): string {
  // 纯 DATE 就是民用日；带时刻的瞬间（上海全天 21 日是 20T16:00Z）必须按时区换，
  // 不能取 UTC 前缀，否则会画到前一天。
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (isAllDay && /^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    const fallback = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    return fallback?.[1] ?? iso.slice(0, 10)
  }
  return formatYmdInZone(date, timeZone)
}
