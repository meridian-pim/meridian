import type { EventOccurrenceOut } from '@/api/events'
import { eventDayKey } from '@/lib/datetime'

import { formatYmdInZone, parseCalendarEventId } from './date'

/**
 * 搜索命中给的是资源 id，日历画的是 occurrence。
 * 锚点日与 SearchResults 写入 URL 的 date 同一套编码（用户时区 / 全天 DATE 前缀）。
 */
export function occurrenceOnAnchorDate(
  instanceStart: string,
  anchorDate: string,
  timeZone: string,
  isAllDay = false,
): boolean {
  return eventDayKey(instanceStart, isAllDay, timeZone) === anchorDate
}

/** FullCalendar 的 activeEnd 是开区间；锚点日落在窗口内才去解析深链，避免用上一屏的缓存数据误判 miss。 */
export function rangeCoversAnchorDate(
  window: { start: string; end: string },
  anchorDate: string,
  timeZone: string,
): boolean {
  const start = new Date(window.start)
  const end = new Date(window.end)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return false
  const startDay = formatYmdInZone(start, timeZone)
  const endDay = formatYmdInZone(end, timeZone)
  return startDay <= anchorDate && anchorDate < endDay
}

export type EventDeepLinkResolution =
  | { status: 'hit'; occurrence: EventOccurrenceOut; revealCollection: boolean }
  | { status: 'miss' }

/**
 * 在已拉取的窗口里定位深链目标。
 * 不看 overlay 过滤后的可见列表——隐藏日历要与「窗口里没有」区分开。
 */
export function resolveEventDeepLink(input: {
  eventId: number
  anchorDate: string
  timeZone: string
  occurrences: readonly EventOccurrenceOut[]
  isCollectionVisible: (collectionId: number) => boolean
}): EventDeepLinkResolution {
  const onDay = input.occurrences.filter(
    (occ) =>
      occ.id === input.eventId &&
      occurrenceOnAnchorDate(occ.instance_start, input.anchorDate, input.timeZone, occ.is_all_day),
  )
  if (onDay.length === 0) return { status: 'miss' }

  const occurrence = onDay.reduce((earliest, occ) =>
    occ.instance_start < earliest.instance_start ? occ : earliest,
  )
  return {
    status: 'hit',
    occurrence,
    revealCollection: !input.isCollectionVisible(occurrence.collection_id),
  }
}

/**
 * `?calendar=` 只把那一个日历重新勾上，不关其它（docs/11 §9.7）。
 * 非法 / 缺省返回 null；是否 toast 由 `reveal` 决定。
 */
export function resolveCalendarOverlayDeepLink(input: {
  raw: unknown
  isCollectionVisible: (id: number) => boolean
}): { collectionId: number; reveal: boolean } | null {
  const collectionId = parseCalendarEventId(input.raw)
  if (collectionId == null) return null
  return {
    collectionId,
    reveal: !input.isCollectionVisible(collectionId),
  }
}
