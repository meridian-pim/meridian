import { weekStartToFirstDay } from '@/lib/datetime'

export const WEEKDAY_KEYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'] as const
export type WeekdayKey = (typeof WEEKDAY_KEYS)[number]

export const ISO_WEEK_STARTS = [1, 2, 3, 4, 5, 6, 7] as const

/** 预览条从周起始日起排 7 天。`weekStart` 是 ISO 1–7，转换走 `weekStartToFirstDay`。 */
export function weekPreviewOrder(weekStart: number): WeekdayKey[] {
  const first = weekStartToFirstDay(weekStart)
  return WEEKDAY_KEYS.map((_, index) => WEEKDAY_KEYS[(first + index) % 7] ?? 'mon')
}
