/**
 * 自然语言日期解析。纯函数，不碰 DOM。组件只负责展示结果。
 *
 * 支持中文「今天 / 明天 / 下周一 / 9月7日」和少量英文。返回本地日历日的
 * `YYYY-MM-DD`；解析失败返回 null。
 */

const WEEKDAY_ZH: Record<string, number> = {
  日: 0,
  天: 0,
  一: 1,
  二: 2,
  三: 3,
  四: 4,
  五: 5,
  六: 6,
}

const WEEKDAY_EN: Record<string, number> = {
  sunday: 0,
  sun: 0,
  monday: 1,
  mon: 1,
  tuesday: 2,
  tue: 2,
  tues: 2,
  wednesday: 3,
  wed: 3,
  thursday: 4,
  thu: 4,
  thur: 4,
  thurs: 4,
  friday: 5,
  fri: 5,
  saturday: 6,
  sat: 6,
}

export interface ParseNaturalDateOptions {
  /** 参考「现在」。默认 `new Date()`。测试里传入固定值。 */
  now?: Date
  /**
   * ISO 周起始：1=周一 … 7=周日。仅影响「本周 / 下周」无星期几时的锚点。
   * 缺省 1（周一），与后端 `users.week_start` 默认一致。
   */
  weekStart?: number
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

export function toIsoDate(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

function atLocalMidnight(year: number, monthIndex: number, day: number): Date | null {
  if (monthIndex < 0 || monthIndex > 11 || day < 1 || day > 31) return null
  const date = new Date(year, monthIndex, day)
  if (date.getFullYear() !== year || date.getMonth() !== monthIndex || date.getDate() !== day) {
    return null
  }
  date.setHours(0, 0, 0, 0)
  return date
}

function addDays(base: Date, days: number): Date {
  const next = new Date(base.getTime())
  next.setDate(next.getDate() + days)
  next.setHours(0, 0, 0, 0)
  return next
}

function startOfWeek(now: Date, weekStartIso: number): Date {
  const jsStart = weekStartIso === 7 ? 0 : weekStartIso
  const delta = (now.getDay() - jsStart + 7) % 7
  return addDays(now, -delta)
}

function weekdayOfWeek(now: Date, weekday: number, weekOffset: number, weekStartIso: number): Date {
  const start = addDays(startOfWeek(now, weekStartIso), weekOffset * 7)
  const jsStart = weekStartIso === 7 ? 0 : weekStartIso
  const delta = (weekday - jsStart + 7) % 7
  return addDays(start, delta)
}

function parseWeekdayToken(token: string): number | null {
  if (token in WEEKDAY_ZH) return WEEKDAY_ZH[token] ?? null
  const en = WEEKDAY_EN[token]
  return en === undefined ? null : en
}

function parseMdYmd(input: string, now: Date): Date | null {
  const iso = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(input)
  if (iso) {
    const year = Number(iso[1])
    const month = Number(iso[2])
    const day = Number(iso[3])
    return atLocalMidnight(year, month - 1, day)
  }

  const ymdZh = /^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?$/.exec(input)
  if (ymdZh) {
    return atLocalMidnight(Number(ymdZh[1]), Number(ymdZh[2]) - 1, Number(ymdZh[3]))
  }

  const mdZh = /^(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?$/.exec(input)
  if (mdZh) {
    const month = Number(mdZh[1])
    const day = Number(mdZh[2])
    let candidate = atLocalMidnight(now.getFullYear(), month - 1, day)
    if (!candidate) return null
    if (candidate < now) {
      candidate = atLocalMidnight(now.getFullYear() + 1, month - 1, day)
    }
    return candidate
  }

  const mdEn = /^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:,\s*(\d{4}))?$/i.exec(
    input,
  )
  if (mdEn) {
    const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
    const token = (mdEn[1] ?? '').slice(0, 3).toLowerCase()
    const monthIndex = months.indexOf(token === 'sep' ? 'sep' : token)
    const day = Number(mdEn[2])
    const year = mdEn[3] ? Number(mdEn[3]) : now.getFullYear()
    if (monthIndex < 0) return null
    let candidate = atLocalMidnight(year, monthIndex, day)
    if (!candidate) return null
    if (!mdEn[3] && candidate < now) {
      candidate = atLocalMidnight(year + 1, monthIndex, day)
    }
    return candidate
  }

  return null
}

/**
 * 解析自然语言日期。空白或无法识别时返回 null，不抛。
 */
export function parseNaturalDate(input: string, options: ParseNaturalDateOptions = {}): string | null {
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  const raw = input.trim().toLowerCase().replace(/\s+/g, '')
  if (!raw) return null

  const now = options.now ? new Date(options.now.getTime()) : new Date()
  now.setHours(0, 0, 0, 0)
  const weekStart = options.weekStart && options.weekStart >= 1 && options.weekStart <= 7 ? options.weekStart : 1

  if (raw === '今天' || raw === '今日' || raw === 'today') return toIsoDate(now)
  if (raw === '明天' || raw === 'tomorrow') return toIsoDate(addDays(now, 1))
  if (raw === '后天') return toIsoDate(addDays(now, 2))
  if (raw === '昨天' || raw === 'yesterday') return toIsoDate(addDays(now, -1))
  if (raw === '前天') return toIsoDate(addDays(now, -2))

  const relativeDays = /^(?:(\d+)\s*天(?:之)?([前后])|([+-]?\d+)\s*d(?:ays?)?)$/i.exec(input.trim())
  if (relativeDays) {
    if (relativeDays[1] && relativeDays[2]) {
      const n = Number(relativeDays[1])
      const sign = relativeDays[2] === '后' ? 1 : -1
      return toIsoDate(addDays(now, sign * n))
    }
    if (relativeDays[3]) {
      return toIsoDate(addDays(now, Number(relativeDays[3])))
    }
  }

  const zhWeek = /^(上|本|这|下)?(?:周|星期|礼拜)([日天一二三四五六])$/.exec(raw)
  if (zhWeek?.[2]) {
    const weekday = parseWeekdayToken(zhWeek[2])
    if (weekday === null) return null
    const prefix = zhWeek[1]
    if (prefix === '上') return toIsoDate(weekdayOfWeek(now, weekday, -1, weekStart))
    if (prefix === '下') return toIsoDate(weekdayOfWeek(now, weekday, 1, weekStart))
    if (prefix === '本' || prefix === '这') return toIsoDate(weekdayOfWeek(now, weekday, 0, weekStart))
    const delta = (weekday - now.getDay() + 7) % 7
    return toIsoDate(addDays(now, delta))
  }

  if (raw === '本周' || raw === '这周' || raw === 'thisweek') {
    return toIsoDate(startOfWeek(now, weekStart))
  }
  if (raw === '下周' || raw === 'nextweek') {
    return toIsoDate(addDays(startOfWeek(now, weekStart), 7))
  }
  if (raw === '上周' || raw === 'lastweek') {
    return toIsoDate(addDays(startOfWeek(now, weekStart), -7))
  }

  const enWeek = /^(this|next|last)?\s*(sunday|monday|tuesday|wednesday|thursday|friday|saturday|sun|mon|tue|tues|wed|thu|thur|thurs|fri|sat)$/i.exec(
    input.trim(),
  )
  if (enWeek?.[2]) {
    const weekday = parseWeekdayToken(enWeek[2].toLowerCase())
    if (weekday === null) return null
    const prefix = (enWeek[1] ?? 'this').toLowerCase()
    if (prefix === 'last') return toIsoDate(weekdayOfWeek(now, weekday, -1, weekStart))
    if (prefix === 'next') return toIsoDate(weekdayOfWeek(now, weekday, 1, weekStart))
    return toIsoDate(weekdayOfWeek(now, weekday, 0, weekStart))
  }

  const named = parseMdYmd(input.trim(), now)
  return named ? toIsoDate(named) : null
}
