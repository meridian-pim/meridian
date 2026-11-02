/**
 * 基础 RRULE 的解析 / 序列化。后端把 RRULE 当 token 原样写入
 * （见 formats/ical/from_fields._ical_token），我们负责 UI 状态往返。
 *
 * 能表达的预设：不重复 / 每天 / 每周 / 每月 / 每年。带 INTERVAL≠1、
 * 序数 BYDAY（1MO）、BYSETPOS 等的规则落进 custom，保留原文。
 */

export const WEEKDAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'] as const
export type Weekday = (typeof WEEKDAYS)[number]

export type RecurrenceFreq = 'none' | 'daily' | 'weekly' | 'monthly' | 'yearly' | 'custom'

export type RecurrenceEnd = 'never' | 'until' | 'count'

export interface RecurrenceValue {
  freq: RecurrenceFreq
  interval: number
  byDay: Weekday[]
  byMonthDay: number | null
  until: string | null
  count: number | null
  wkst: Weekday | null
  /** 无法映射到预设时保留的原始 RRULE（不含 RRULE: 前缀） */
  raw: string | null
}

const WEEKDAY_SET = new Set<string>(WEEKDAYS)
const PRESET_FREQ = new Set(['DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'])
const KNOWN_KEYS = new Set([
  'FREQ',
  'INTERVAL',
  'BYDAY',
  'BYMONTHDAY',
  'COUNT',
  'UNTIL',
  'WKST',
])

function emptyValue(): RecurrenceValue {
  return {
    freq: 'none',
    interval: 1,
    byDay: [],
    byMonthDay: null,
    until: null,
    count: null,
    wkst: null,
    raw: null,
  }
}

function parseParts(input: string): Map<string, string> {
  const parts = new Map<string, string>()
  const trimmed = input.trim().replace(/^RRULE:/i, '')
  if (!trimmed) return parts
  for (const piece of trimmed.split(';')) {
    if (!piece) continue
    const eq = piece.indexOf('=')
    if (eq <= 0) continue
    const key = piece.slice(0, eq).toUpperCase()
    const value = piece.slice(eq + 1)
    parts.set(key, value)
  }
  return parts
}

function isPlainWeekday(token: string): token is Weekday {
  return WEEKDAY_SET.has(token)
}

function parseByDay(raw: string | undefined): Weekday[] | 'complex' {
  if (!raw) return []
  const days: Weekday[] = []
  for (const token of raw.split(',')) {
    const part = token.trim().toUpperCase()
    if (!part) continue
    if (!isPlainWeekday(part)) return 'complex'
    if (!days.includes(part)) days.push(part)
  }
  return days
}

function parsePositiveInt(raw: string | undefined, fallback: number): number | null {
  if (raw === undefined || raw === '') return fallback
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  if (!/^\d+$/.test(raw)) return null
  const value = Number.parseInt(raw, 10)
  if (!Number.isFinite(value) || value < 1) return null
  return value
}

function freqFromIcal(freq: string): RecurrenceFreq | null {
  if (freq === 'DAILY') return 'daily'
  if (freq === 'WEEKLY') return 'weekly'
  if (freq === 'MONTHLY') return 'monthly'
  if (freq === 'YEARLY') return 'yearly'
  return null
}

/**
 * 把 RRULE 字符串解析成 UI 状态。空 / null → 不重复。
 * 无法安全映射到预设时 freq='custom' 且 raw 为原文。
 */
export function parseRRule(input: string | null | undefined): RecurrenceValue {
  const value = emptyValue()
  if (input === null || input === undefined) return value
  const trimmed = input.trim()
  if (!trimmed) return value

  const parts = parseParts(trimmed)
  const freqRaw = (parts.get('FREQ') ?? '').toUpperCase()
  if (!PRESET_FREQ.has(freqRaw)) {
    return { ...value, freq: 'custom', raw: trimmed.replace(/^RRULE:/i, '') }
  }

  const interval = parsePositiveInt(parts.get('INTERVAL'), 1)
  const count = parts.has('COUNT') ? parsePositiveInt(parts.get('COUNT'), 0) : null
  const until = parts.get('UNTIL') ?? null
  const wkstRaw = parts.get('WKST')?.toUpperCase()
  const wkst = wkstRaw && isPlainWeekday(wkstRaw) ? wkstRaw : null
  const byDay = parseByDay(parts.get('BYDAY'))
  const byMonthDayRaw = parts.get('BYMONTHDAY')
  let byMonthDay: number | null = null
  if (byMonthDayRaw) {
    if (!/^-?\d+$/.test(byMonthDayRaw)) {
      return { ...value, freq: 'custom', raw: trimmed.replace(/^RRULE:/i, '') }
    }
    byMonthDay = Number.parseInt(byMonthDayRaw, 10)
  }

  const extraKeys = [...parts.keys()].filter((key) => !KNOWN_KEYS.has(key))
  const days = byDay === 'complex' ? null : byDay
  const complex =
    interval === null ||
    (parts.has('COUNT') && (count === null || count < 1)) ||
    days === null ||
    extraKeys.length > 0 ||
    (wkstRaw !== undefined && wkst === null) ||
    (freqRaw === 'MONTHLY' && days !== null && days.length > 0) ||
    (freqRaw !== 'WEEKLY' && days !== null && days.length > 0) ||
    (freqRaw !== 'MONTHLY' && byMonthDay !== null)

  if (complex) {
    return { ...value, freq: 'custom', raw: trimmed.replace(/^RRULE:/i, '') }
  }

  const freq = freqFromIcal(freqRaw)
  if (!freq) {
    return { ...value, freq: 'custom', raw: trimmed.replace(/^RRULE:/i, '') }
  }

  return {
    freq,
    interval: interval ?? 1,
    byDay: days ?? [],
    byMonthDay,
    until,
    count: count !== null && count >= 1 ? count : null,
    wkst,
    raw: null,
  }
}

function joinDays(days: readonly Weekday[]): string {
  const order = new Map(WEEKDAYS.map((day, index) => [day, index]))
  return [...days]
    .sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
    .join(',')
}

/**
 * 把 UI 状态编成 RRULE 字符串。不重复返回 null。
 * custom 且有 raw 时原样返回（去掉 RRULE: 前缀）。
 */
export function formatRRule(value: RecurrenceValue): string | null {
  if (value.freq === 'none') return null
  if (value.freq === 'custom') {
    const raw = value.raw?.trim().replace(/^RRULE:/i, '') ?? ''
    return raw.length > 0 ? raw : null
  }

  const freq =
    value.freq === 'daily'
      ? 'DAILY'
      : value.freq === 'weekly'
        ? 'WEEKLY'
        : value.freq === 'monthly'
          ? 'MONTHLY'
          : 'YEARLY'

  const parts = [`FREQ=${freq}`]
  const interval = value.interval >= 1 ? value.interval : 1
  if (interval !== 1) parts.push(`INTERVAL=${interval}`)
  if (value.freq === 'weekly' && value.byDay.length > 0) {
    parts.push(`BYDAY=${joinDays(value.byDay)}`)
  }
  if (value.freq === 'monthly' && value.byMonthDay !== null) {
    parts.push(`BYMONTHDAY=${value.byMonthDay}`)
  }
  if (value.count !== null && value.count >= 1) {
    parts.push(`COUNT=${value.count}`)
  } else if (value.until) {
    parts.push(`UNTIL=${value.until.replaceAll('-', '')}`)
  }
  if (value.wkst) parts.push(`WKST=${value.wkst}`)
  return parts.join(';')
}

export function recurrenceEndOf(value: RecurrenceValue): RecurrenceEnd {
  if (value.count !== null && value.count >= 1) return 'count'
  if (value.until) return 'until'
  return 'never'
}
