import type { HistoryVersion } from '@/api/history'

export type LineOp = 'eq' | 'del' | 'add'

export interface LineHunk {
  op: LineOp
  text: string
}

/** 每次保存都会变、对用户无意义的行。 */
const NOISE_LINE = /^(DTSTAMP|LAST-MODIFIED|CREATED|REV|SEQUENCE)[:;]/i

export function isNoiseLine(text: string): boolean {
  return NOISE_LINE.test(text)
}

export function unfoldCalendarText(raw: string): string {
  return raw.replace(/\r\n|\r/g, '\n').replace(/\n[ \t]/g, '')
}

export function previousVersion<T extends { version: number }>(
  items: readonly T[],
  current: number,
): T | undefined {
  return [...items]
    .filter((item) => item.version < current)
    .sort((a, b) => a.version - b.version)
    .at(-1)
}

export function latestVersion<T extends { version: number }>(items: readonly T[]): T | undefined {
  return [...items].sort((a, b) => a.version - b.version).at(-1)
}

export function lineDiff(oldText: string, newText: string): LineHunk[] {
  const a = unfoldCalendarText(oldText).split('\n')
  const b = unfoldCalendarText(newText).split('\n')
  const n = a.length
  const m = b.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => Array<number>(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i]![j] = a[i] === b[j] ? dp[i + 1]![j + 1]! + 1 : Math.max(dp[i + 1]![j]!, dp[i]![j + 1]!)
    }
  }
  const out: LineHunk[] = []
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      out.push({ op: 'eq', text: a[i]! })
      i += 1
      j += 1
    } else if (dp[i + 1]![j]! >= dp[i]![j + 1]!) {
      out.push({ op: 'del', text: a[i]! })
      i += 1
    } else {
      out.push({ op: 'add', text: b[j]! })
      j += 1
    }
  }
  while (i < n) {
    out.push({ op: 'del', text: a[i]! })
    i += 1
  }
  while (j < m) {
    out.push({ op: 'add', text: b[j]! })
    j += 1
  }
  return out
}

export function changedLines(hunks: readonly LineHunk[]): LineHunk[] {
  return hunks.filter((hunk) => hunk.op !== 'eq' && hunk.text.length > 0)
}

export function hasVisibleLineChanges(hunks: readonly LineHunk[]): boolean {
  return changedLines(hunks).some((hunk) => !isNoiseLine(hunk.text))
}

export function visibleChangedLines(hunks: readonly LineHunk[]): LineHunk[] {
  return changedLines(hunks).filter((hunk) => !isNoiseLine(hunk.text))
}

export function rawPair(
  items: readonly HistoryVersion[],
  current: number,
): { oldRaw: string; newRaw: string } | null {
  const selected = items.find((item) => item.version === current)
  const previous = previousVersion(items, current)
  if (!selected?.raw_data || !previous?.raw_data) return null
  return { oldRaw: previous.raw_data, newRaw: selected.raw_data }
}
