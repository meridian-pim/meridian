import type { WidgetOccurrence } from '@/components/widget/types'
import { parseLinkedText } from '@/lib/linkedText'
import { normalizeTagName } from '@/lib/tags'

export function isCompletedStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'COMPLETED'
}

export function isCancelledStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'CANCELLED'
}

export function isTaskCompleted(item: Pick<WidgetOccurrence, 'status' | 'percent_complete'>): boolean {
  return isCompletedStatus(item.status) || item.percent_complete === 100
}

/** Re-attach CATEGORIES as `#tag` chips when the write path stripped trailing hashtags. */
export function displayTitleWithTags(summary: string | null | undefined, tags: string[]): string {
  const base = (summary ?? '').trim()
  const already = new Set(
    parseLinkedText(base)
      .filter((segment) => segment.kind === 'tag' && segment.tag)
      .map((segment) => segment.tag as string),
  )
  const extras = tags
    .map((tag) => normalizeTagName(tag))
    .filter((tag) => tag.length > 0 && !already.has(tag))
    .map((tag) => `#${tag}`)
  if (extras.length === 0) return base
  return base ? `${base} ${extras.join(' ')}` : extras.join(' ')
}

export function occurrenceDueKey(
  item: Pick<WidgetOccurrence, 'due' | 'instance_start' | 'is_all_day' | 'undated'>,
  timeZone: string,
): string | null {
  if (item.undated) return null
  // nosemgrep: nodejs_scan.javascript-dos-rule-regex_dos
  const iso = item.due ?? item.instance_start
  if (!iso) return null
  if (item.is_all_day) {
    const match = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    if (match?.[1]) return match[1]
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    const fallback = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    return fallback?.[1] ?? null
  }
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(date)
  const year = parts.find((part) => part.type === 'year')?.value
  const month = parts.find((part) => part.type === 'month')?.value
  const day = parts.find((part) => part.type === 'day')?.value
  if (!year || !month || !day) return iso.slice(0, 10)
  return `${year}-${month}-${day}`
}

export function isTaskOverdue(item: WidgetOccurrence, today: string, timeZone: string): boolean {
  if (item.undated) return false
  if (isTaskCompleted(item) || isCancelledStatus(item.status)) return false
  const due = occurrenceDueKey(item, timeZone)
  return due != null && due < today
}

export function formatHm(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return new Intl.DateTimeFormat(undefined, {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function relativeDateLabel(
  iso: string | null | undefined,
  today: string,
  timeZone: string,
  tomorrowLabel: string,
): string {
  if (!iso) return ''
  const key = occurrenceDueKey(
    { due: iso, instance_start: iso, is_all_day: true, undated: false },
    timeZone,
  )
  if (!key) return ''
  if (key === today) return ''
  const todayDate = new Date(`${today}T12:00:00Z`)
  const target = new Date(`${key}T12:00:00Z`)
  const delta = Math.round((target.getTime() - todayDate.getTime()) / 86_400_000)
  if (delta === 1) return tomorrowLabel
  return key
}
