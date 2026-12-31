import { parseNaturalDate } from '@/lib/naturalDate'

export const kinds = ['event', 'task', 'time', 'contact'] as const
export type Kind = (typeof kinds)[number]
const switches: Record<string, Kind> = {
  日程: 'event',
  e: 'event',
  待办: 'task',
  t: 'task',
  工时: 'time',
  w: 'time',
  联系人: 'contact',
  c: 'contact',
}
export const repeats: Record<string, string> = {
  每天: 'FREQ=DAILY',
  每周: 'FREQ=WEEKLY',
  每月: 'FREQ=MONTHLY',
  每年: 'FREQ=YEARLY',
}
for (const [i, day] of ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'].entries()) {
  repeats['每周' + '一二三四五六日'[i]] = 'FREQ=WEEKLY;BYDAY=' + day
}

const day =
  /^(今天|明天|后天|昨天|前天|(?:上|本|这|下)?(?:周|星期)[一二三四五六日天]|\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2})/
const clock =
  /^(上午|下午|晚上|中午|早上)?(\d{1,2}|十[一二]?|[一二两三四五六七八九])(?:([:：。．])([0-5]\d)|点(半|[0-5]?\d分)?)/
function readClock(raw: string) {
  const m = clock.exec(raw)
  if (!m) return
  const word = m[2]!.replace('两', '二')
  let hour = /^\d/.test(word)
    ? Number(word)
    : word.startsWith('十')
      ? 10 + '十一二'.indexOf(word.slice(1))
      : '〇一二三四五六七八九'.indexOf(word)
  if (hour > 23 || (m[1] && (hour > 12 || hour === 0))) return
  if (m[1] && ['下午', '晚上', '中午'].includes(m[1]) && hour < 12) hour += 12
  if (m[1] === '上午' && hour === 12) hour = 0
  const minute = m[4] ?? (m[5] === '半' ? '30' : (m[5]?.slice(0, -1) ?? '').padStart(2, '0'))
  return { value: String(hour).padStart(2, '0') + ':' + minute, rest: raw.slice(m[0].length) }
}

function temporal(raw: string, today: string, natural = false) {
  const d = day.exec(raw)?.[0]
  const date = d ? parseNaturalDate(d, { now: new Date(today + 'T12:00:00') }) : today
  if (!date || (natural && !d)) return
  const tail = raw.slice(d?.length ?? 0)
  if (!tail && d && !natural) return { start: date, rest: '' }
  // 没有时段、分钟或显式命令时，“三点”也可能指三项建议。
  if (natural && /^(?:\d{1,2}|十[一二]?|[一二两三四五六七八九])点(?!半|[0-5]?\d分)/.test(tail))
    return
  const first = readClock(tail)
  if (!first) return
  // 小数的后半段与单位属于标题，不能因前面有“下午”就拆成时间。
  if (
    natural &&
    /^(?:[零〇一二两三四五六七八九十百千万亿]*(?:元|块|美元|人民币|公斤|千克|公里|吨|克|斤|米))/.test(
      first.rest,
    )
  )
    return
  const start = date + 'T' + first.value
  if (/^[-–至~]/.test(first.rest)) {
    const second = readClock(first.rest.slice(1))
    if (!second || second.rest) return
    return { start, end: date + 'T' + second.value, rest: '' }
  }
  if (first.rest && (!natural || !/^\p{Script=Han}/u.test(first.rest))) return
  return { start, rest: first.rest }
}

export interface Fields {
  start: string
  end: string
  due: string
  priority: number
  reminder: string
  repeat: string
  tags: string[]
  project: number | null
}
// 条目名称来自搜索结果，引用中的命令样式文字永远按正文处理。
function references(line: string) {
  // 仅词首 @ 开启引用。名称内部的邮箱不截断引用，独立的新 @ 重置起点。
  const ranges: { start: number; end: number }[] = []
  let start = -1
  for (const match of line.matchAll(/(?<!\S)@| \((?:task|event|contact)\.\d+\.[^)]+\)/gu)) {
    if (match[0] === '@') start = match.index!
    else if (start >= 0) {
      ranges.push({ start, end: match.index! + match[0].length })
      start = -1
    }
  }
  return ranges
}
export function typeCommand(line: string) {
  const linked = references(line)
  let result: Kind | undefined
  for (const match of line.matchAll(/(?:^|\s)[/／](日程|待办|工时|联系人|[etwc])(?=\s|$)/gu))
    if (!linked.some((m) => match.index! >= m.start && match.index! < m.end))
      result = switches[match[1]!]
  return result
}

// 只从提交标题中剔除已完整识别的片段。原始输入不回写，撤销和禁用都能恢复。
export function parseLine(
  line: string,
  kind: Kind,
  today: string,
  projects: readonly { id: number; name: string }[],
  ignoreNatural = false,
) {
  const fields: Partial<Fields> = {}
  const schedule = kind === 'event' || kind === 'task'
  let natural = false
  let title = '',
    cursor = 0
  const tokens = [...line.matchAll(/\S+/gu)]
  const linked = references(line)
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    const word = token[0]
    const index = token.index!
    if (linked.some((m) => index >= m.start && index < m.end)) continue
    let until = index + word.length
    if (/^[/／](日程|待办|工时|联系人|[etwc])$/.test(word)) {
      // 类型命令只影响面板。
    } else if (kind !== 'contact' && /^[;；!！]/.test(word)) {
      const value = temporal(word.slice(1), today)
      if (!value) continue
      if (/^[!！]/.test(word)) {
        if (kind !== 'task' || value.end || fields.due) continue
        fields.due = value.start
      } else {
        if (fields.start || (value.end && kind === 'task' && fields.due)) continue
        fields.start = value.start
        if (value.end) fields[kind === 'task' ? 'due' : 'end'] = value.end
      }
    } else if (schedule && /^p[123]$/.test(word) && !fields.priority) {
      fields.priority = [0, 1, 5, 9][Number(word[1])]!
    } else if (schedule && /^[/／](a|提醒|r|重复)$/.test(word)) {
      const arg = tokens[i + 1]
      if (!arg) continue
      if (/(a|提醒)$/.test(word)) {
        const m = /^(\d{1,4})(m|分钟|h|小时)$/.exec(arg[0])
        if (!m || fields.reminder) continue
        fields.reminder = String(Number(m[1]) * (m[2] === 'h' || m[2] === '小时' ? 60 : 1))
      } else {
        if (!Object.hasOwn(repeats, arg[0]) || fields.repeat) continue
        fields.repeat = arg[0]
      }
      until = arg.index! + arg[0].length
      i++
    } else if (kind !== 'time' && /^[#＃][\p{L}_][\p{L}\p{N}_-]*$/u.test(word)) {
      ;(fields.tags ??= []).push(word.slice(1))
    } else if (kind !== 'contact' && /^[+＋][^\d+＋\s]/.test(word) && !fields.project) {
      const found = projects.filter((p) => p.name === word.slice(1))
      if (found.length !== 1) continue
      fields.project = found[0]!.id
    } else if (!ignoreNatural && kind !== 'contact' && index === 0) {
      const value = temporal(word, today, true)
      if (!value) continue
      natural = true
      fields.start = value.start
      if (value.end) fields[kind === 'task' ? 'due' : 'end'] = value.end
      until -= value.rest.length
    } else continue
    const part = line.slice(cursor, index)
    if (!cursor || part.trim()) title += part
    cursor = until
  }
  return { fields, title: (title + line.slice(cursor)).trim(), natural }
}
