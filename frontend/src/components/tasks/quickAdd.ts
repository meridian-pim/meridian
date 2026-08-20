import { extractHashtags } from '@/lib/tags'
import { parseNaturalDate } from '@/lib/naturalDate'

export interface ParsedQuickAdd {
  summary: string
  tags: string[]
  due: string | null
}

function takeTrailingDate(text: string, now?: Date, weekStart?: number): { text: string; due: string | null } {
  const trimmed = text.trim()
  if (!trimmed) return { text: '', due: null }

  const tokens = trimmed.split(/\s+/)
  const last = tokens[tokens.length - 1]
  if (!last || tokens.length < 2) {
    const whole = parseNaturalDate(trimmed, { now, weekStart })
    return whole ? { text: trimmed, due: whole } : { text: trimmed, due: null }
  }

  const asDate = parseNaturalDate(last, { now, weekStart })
  if (!asDate) return { text: trimmed, due: null }
  return { text: tokens.slice(0, -1).join(' '), due: asDate }
}

/** 标题 + 末尾 #tag + 末尾自然日期（「明天」「下周一」）。 */
export function parseQuickAdd(raw: string, options: { now?: Date; weekStart?: number } = {}): ParsedQuickAdd {
  const { text, tags } = extractHashtags(raw)
  const { text: summary, due } = takeTrailingDate(text, options.now, options.weekStart)
  return { summary: summary.trim(), tags, due }
}
