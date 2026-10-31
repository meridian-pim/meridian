import { fromDate, parseDateTime, toZoned } from '@internationalized/date'

import { formatCivilDateLabel } from '@/lib/datetime'

import { addDaysYmd, eventDayKey, todayInZone } from './date'

function pad2(n: number): string {
  return String(n).padStart(2, '0')
}

export function isoToDateTimeLocal(iso: string, timeZone: string): string {
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(iso)) return iso
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso.slice(0, 16)
  const zoned = fromDate(date, timeZone)
  return `${zoned.year}-${pad2(zoned.month)}-${pad2(zoned.day)}T${pad2(zoned.hour)}:${pad2(zoned.minute)}`
}

export function isoToDateInput(iso: string, timeZone: string): string {
  return eventDayKey(iso, true, timeZone)
}

export function dateTimeLocalToIso(local: string, timeZone: string): string {
  const value = local.length >= 16 ? local.slice(0, 16) : local
  const dt = parseDateTime(value)
  return toZoned(dt, timeZone).toDate().toISOString()
}

/**
 * datetime-local → 带偏移的 ISO，开头仍是墙上时间。
 * FullCalendar 选区和 `slice(0, 16)` 都能对上。
 */
export function dateTimeLocalToOffsetIso(local: string, timeZone: string): string {
  const value = local.length >= 16 ? local.slice(0, 16) : local
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return local
  const instant = new Date(dateTimeLocalToIso(value, timeZone))
  const asUtc = Date.parse(`${value}:00Z`)
  if (Number.isNaN(instant.getTime()) || Number.isNaN(asUtc)) return `${value}:00`
  const offsetMin = Math.round((asUtc - instant.getTime()) / 60_000)
  const sign = offsetMin >= 0 ? '+' : '-'
  const abs = Math.abs(offsetMin)
  const hh = String(Math.floor(abs / 60)).padStart(2, '0')
  const mm = String(abs % 60).padStart(2, '0')
  return `${value}:00${sign}${hh}:${mm}`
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

/**
 * `c` / 顶栏新建：锚点日用正在看的那天。
 * 若锚点就是今天，时刻取现在往后取整到 30 分钟、时长一小时；
 * 跨过当天则仍用 09:00–10:00，不改 URL 锚点日。
 */
export function snappedCreateTimes(
  anchorDay: string,
  timeZone: string,
  now: Date = new Date(),
): { start: string; end: string } {
  const fallback = { start: `${anchorDay}T09:00`, end: `${anchorDay}T10:00` }
  if (!anchorDay || todayInZone(timeZone, now) !== anchorDay) return fallback
  const zoned = fromDate(now, timeZone)
  let minutes = zoned.hour * 60 + zoned.minute
  if (zoned.second > 0 || zoned.millisecond > 0) minutes += 1
  const slot = Math.ceil(minutes / 30) * 30
  if (slot + 60 >= 24 * 60) return fallback
  const pad = (n: number) => String(n).padStart(2, '0')
  const endSlot = slot + 60
  return {
    start: `${anchorDay}T${pad(Math.floor(slot / 60))}:${pad(slot % 60)}`,
    end: `${anchorDay}T${pad(Math.floor(endSlot / 60))}:${pad(endSlot % 60)}`,
  }
}

export function timePartOfFormTime(value: string): string | null {
  return FORM_TIME.exec(value)?.[1] ?? null
}

/**
 * 全天 DTEND 是开区间。传入的 end / start 必须已是民用 `YYYY-MM-DD`。
 * `end <= start` 说明已经是闭区间（或同一天），不再减一天。
 */
export function exclusiveEndToInclusive(end: string, allDay: boolean, start?: string): string {
  if (!allDay) return end
  const endYmd = end.slice(0, 10)
  if (start !== undefined) {
    const startYmd = start.slice(0, 10)
    if (endYmd <= startYmd) return startYmd
  }
  return addDaysYmd(endYmd, -1)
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
    const endCivil = endIso ? isoToDateInput(endIso, timeZone) : start
    const endInclusive = exclusiveEndToInclusive(endCivil, true, start)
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

const RANGE_SEP = ' – '

/**
 * 日历悬停 / 条上区间：同日定时只写钟点，跨天带日期，全天单日只写开始日。
 * 无开始返回空串；无结束只写开始侧。
 */
export function formatCalendarRange(
  startIso: string,
  endIso: string | null | undefined,
  allDay: boolean,
  timeZone: string,
  locale: string,
): string {
  if (!startIso) return ''
  if (allDay) {
    const start = isoToDateInput(startIso, timeZone)
    if (!start) return ''
    const startLabel = formatCivilDateLabel(start, locale, timeZone)
    if (!endIso) return startLabel
    const endCivil = isoToDateInput(endIso, timeZone)
    const endInclusive = exclusiveEndToInclusive(endCivil, true, start)
    if (endInclusive === start) return startLabel
    return `${startLabel}${RANGE_SEP}${formatCivilDateLabel(endInclusive, locale, timeZone)}`
  }
  const startLocal = isoToDateTimeLocal(startIso, timeZone)
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(startLocal)) return ''
  const startDay = startLocal.slice(0, 10)
  const startTime = startLocal.slice(11, 16)
  if (!endIso) return startTime
  const endLocal = isoToDateTimeLocal(endIso, timeZone)
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(endLocal)) return startTime
  const endDay = endLocal.slice(0, 10)
  const endTime = endLocal.slice(11, 16)
  if (startDay === endDay) return `${startTime}${RANGE_SEP}${endTime}`
  return `${formatCivilDateLabel(startDay, locale, timeZone)} ${startTime}${RANGE_SEP}${formatCivilDateLabel(endDay, locale, timeZone)} ${endTime}`
}

/** 全天跨天（闭区间多于一日）时条上才写日期区间。 */
export function isAllDayMultiDay(
  startIso: string,
  endIso: string | null | undefined,
  timeZone: string,
): boolean {
  if (!startIso || !endIso) return false
  const start = isoToDateInput(startIso, timeZone)
  const endInclusive = exclusiveEndToInclusive(isoToDateInput(endIso, timeZone), true, start)
  return endInclusive !== start
}

/** 拖/缩放时叠在条两端：计时 HH:mm，全天民用日（结束按闭区间）。 */
export function formatDragEdge(
  iso: string,
  allDay: boolean,
  timeZone: string,
  locale: string,
  edge: 'start' | 'end',
): string {
  if (allDay) {
    const start = isoToDateInput(iso, timeZone)
    const ymd = edge === 'end' ? exclusiveEndToInclusive(start, true) : start
    return formatCivilDateLabel(ymd, locale, timeZone)
  }
  const local = isoToDateTimeLocal(iso, timeZone)
  return local.slice(11, 16)
}
