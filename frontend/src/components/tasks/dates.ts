import { toIsoDate } from '@/lib/naturalDate'

/** 全天到期用日历日（ISO 前缀）；带时刻的用本地日。 */
export function calendarDateKey(iso: string | null | undefined, isAllDay: boolean): string | null {
  if (!iso) return null
  if (isAllDay) {
    const match = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    if (match?.[1]) return match[1]
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    const fallback = /^(\d{4}-\d{2}-\d{2})/.exec(iso)
    return fallback?.[1] ?? null
  }
  return toIsoDate(date)
}

export function todayKey(now: Date = new Date()): string {
  return toIsoDate(now)
}

export function overdueWindowStart(now: Date = new Date()): string {
  const start = new Date(now.getTime())
  start.setDate(start.getDate() - 365)
  return start.toISOString()
}

export function isCompletedStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'COMPLETED'
}

export function isCancelledStatus(status: string | null | undefined): boolean {
  return (status ?? '').toUpperCase() === 'CANCELLED'
}
