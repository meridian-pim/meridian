import type { EventOccurrenceOut } from '@/api/events'
import type { TimeRecordSummaryOut } from '@/api/time'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { dayBoundsIso, formatYmdInZone, todayInZone } from '@/lib/datetime'
import type { OfflineSnapshot } from '@/lib/offlineStore'
import { normalizeTagName } from '@/lib/tags'
import { tagsFromDescription } from '@/lib/timeTags'

type Occurrence = EventOccurrenceOut | TaskOccurrenceOut
export type OfflineResult = { found: true; value: unknown } | { found: false }
const MISSING: OfflineResult = { found: false }

function instant(value: string, zone: string): number {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return Date.parse(dayBoundsIso(value, zone).start)
  return Date.parse(value)
}

function overlaps(
  start: string | null,
  end: string | null,
  params: URLSearchParams,
  zone: string,
): boolean {
  if (!start && !end) return params.get('include_undated') !== 'false'
  const first = instant(start ?? end!, zone)
  const last = instant(end ?? start!, zone)
  const after = params.get('start')
  const before = params.get('end')
  if (after && last < Date.parse(after)) return false
  if (after && last === Date.parse(after) && first !== last) return false
  if (before && first >= Date.parse(before)) return false
  return true
}

function priorityBand(value: number | null): string {
  if (value == null || value === 0) return 'none'
  if (value <= 4) return 'high'
  if (value === 5) return 'medium'
  return 'low'
}

function occurrenceMatches(item: Occurrence, params: URLSearchParams, zone: string): boolean {
  const calendars = params.getAll('calendars')
  if (calendars.length && !calendars.includes(String(item.collection_id))) return false
  const tags = new Set(item.tags.map(normalizeTagName))
  const any = params.getAll('tags_any').map(normalizeTagName)
  const all = params.getAll('tags_all').map(normalizeTagName)
  const excluded = params.getAll('tags_not').map(normalizeTagName)
  if (any.length && !any.some((tag) => tags.has(tag))) return false
  if (!all.every((tag) => tags.has(tag)) || excluded.some((tag) => tags.has(tag))) return false
  const priorities = params.getAll('priority')
  if (priorities.length && !priorities.includes(priorityBand(item.priority))) return false
  const status = params.get('status')
  if (status && item.status?.toUpperCase() !== status.toUpperCase()) return false
  const q = params.get('q')?.trim().toLocaleLowerCase()
  if (q && ![item.summary, item.location].some((value) => value?.toLocaleLowerCase().includes(q)))
    return false
  return overlaps(item.instance_start, item.instance_end, params, zone)
}

function taskMatches(item: TaskOccurrenceOut, params: URLSearchParams, zone: string): boolean {
  if (!occurrenceMatches(item, params, zone)) return false
  const view = params.get('view') ?? 'all'
  const completed = item.status?.toUpperCase() === 'COMPLETED' || item.percent_complete === 100
  if (
    (view === 'all' && !params.has('status') && completed) ||
    (view === 'completed' && !completed)
  )
    return false
  if (view === 'upcoming' && completed) return false
  if (!['all', 'today', 'upcoming', 'completed'].includes(view)) return false
  const today = todayInZone(zone)
  const todayBounds = dayBoundsIso(today, zone)
  const todayStart = Date.parse(todayBounds.start)
  const todayEnd = Date.parse(todayBounds.end)
  const start = item.instance_start ? instant(item.instance_start, zone) : null
  const end = item.instance_end ? instant(item.instance_end, zone) : null
  if (view === 'today') {
    if (item.status?.toUpperCase() === 'CANCELLED') return false
    if (start == null && end == null) {
      if (completed) return false
    } else {
      const first = start ?? todayStart
      const last = end ?? first
      const isToday =
        first === last
          ? first >= todayStart && first < todayEnd
          : first < todayEnd && last > todayStart
      const overdue = (end ?? start ?? todayStart) < todayStart
      if (!isToday && (completed || !overdue)) return false
    }
  }
  if (view === 'upcoming' && !params.has('start') && end != null && end < Date.now()) return false
  for (const [key, value, comparison] of [
    ['start_after', item.instance_start, 'after'],
    ['start_before', item.instance_start, 'before'],
    ['due_after', item.due, 'after'],
    ['due_before', item.due, 'before'],
  ] as const) {
    const bound = params.get(key)
    if (!bound) continue
    if (!value) return false
    const civil = formatYmdInZone(new Date(instant(value, zone)), zone)
    if (comparison === 'after' ? civil < bound : civil > bound) return false
  }
  return true
}

function page(items: unknown[]): OfflineResult {
  return { found: true, value: { items, next_cursor: null } }
}

function rangeIsCached(
  start: string | null,
  end: string | null,
  window: { start: string; end: string } | undefined,
): boolean {
  if (!start || !end || !window) return false
  const requestedStart = Date.parse(start)
  const requestedEnd = Date.parse(end)
  const cachedStart = Date.parse(window.start)
  const cachedEnd = Date.parse(window.end)
  return (
    Number.isFinite(requestedStart) &&
    Number.isFinite(requestedEnd) &&
    Number.isFinite(cachedStart) &&
    Number.isFinite(cachedEnd) &&
    requestedEnd > requestedStart &&
    requestedStart >= cachedStart &&
    requestedEnd <= cachedEnd
  )
}

/** 将无界待办列表约束到快照；将至视图还受在线默认 90 天窗口约束。 */
export function offlineTaskWindowUrl(url: URL, snapshot: OfflineSnapshot): URL | null {
  const window = snapshot.taskWindow
  if (!window) return null
  let start = Date.parse(window.start)
  let end = Date.parse(window.end)
  if (url.searchParams.get('view') === 'upcoming') {
    const now = Date.now()
    start = Math.max(start, now)
    end = Math.min(end, now + 90 * 24 * 60 * 60 * 1000)
  }
  if (!Number.isFinite(start) || !Number.isFinite(end) || start >= end) return null
  const bounded = new URL(url)
  bounded.searchParams.set('start', new Date(start).toISOString())
  bounded.searchParams.set('end', new Date(end).toISOString())
  return bounded
}

/** 读取下载范围内可回答的请求；没有缓存的详情和分页游标明确返回未命中。 */
export function readOfflineRequest(url: URL, snapshot: OfflineSnapshot): OfflineResult {
  if (!url.pathname.startsWith('/api/v1/')) return MISSING
  const path = url.pathname.slice('/api/v1'.length)
  const params = url.searchParams
  if (params.has('cursor')) return MISSING
  const zone = snapshot.user.default_tzid
  if (path === '/calendars') return { found: true, value: snapshot.calendars }
  if (path === '/addressbooks') return { found: true, value: snapshot.addressbooks }
  if (path === '/tags') return { found: true, value: snapshot.tags }
  if (path === '/events') {
    if (!rangeIsCached(params.get('start'), params.get('end'), snapshot.eventWindow)) return MISSING
    return page(snapshot.events.filter((item) => occurrenceMatches(item, params, zone)))
  }
  if (path === '/tasks') {
    if (!rangeIsCached(params.get('start'), params.get('end'), snapshot.taskWindow)) return MISSING
    const items = snapshot.tasks.filter((item) => taskMatches(item, params, zone))
    if (params.get('view') === 'completed')
      items.sort((a, b) => (b.instance_start ?? '').localeCompare(a.instance_start ?? ''))
    return page(items)
  }
  if (path === '/highlights')
    return page(
      snapshot.highlights.filter((item) =>
        overlaps(item.instance_start, item.instance_end, params, zone),
      ),
    )
  if (path === '/contacts') {
    const books = params.getAll('addressbooks')
    const tags = params.getAll('tags_any').map(normalizeTagName)
    const q = params.get('q')?.trim().toLocaleLowerCase()
    return page(
      snapshot.contacts.filter((item) => {
        if (books.length && !books.includes(String(item.collection_id))) return false
        if (tags.length && !item.tags.some((tag) => tags.includes(normalizeTagName(tag))))
          return false
        return (
          !q ||
          [
            item.display_name,
            item.sort_name,
            item.organization,
            item.nickname,
            item.email,
            item.phone,
          ].some((value) => value?.toLocaleLowerCase().includes(q))
        )
      }),
    )
  }
  if (path === '/time-records' || path === '/time-records/running') {
    if (
      path === '/time-records' &&
      !rangeIsCached(params.get('start'), params.get('end'), snapshot.timeWindow)
    )
      return MISSING
    const items = snapshot.timeRecords.filter((item) => {
      if (path.endsWith('/running') && item.ended_at) return false
      const linked = params.get('linked_resource_id')
      if (linked && String(item.linked_resource_id) !== linked) return false
      const start = params.get('start')
      const end = params.get('end')
      return (
        (!end || Date.parse(item.started_at) < Date.parse(end)) &&
        (!start || !item.ended_at || Date.parse(item.ended_at) > Date.parse(start))
      )
    })
    return path.endsWith('/running') ? { found: true, value: items } : page(items)
  }
  if (path === '/time-records/summary') {
    const startValue = params.get('start')
    const endValue = params.get('end')
    if (
      startValue == null ||
      endValue == null ||
      !rangeIsCached(startValue, endValue, snapshot.timeWindow)
    )
      return MISSING
    const start = Date.parse(startValue)
    const end = Date.parse(endValue)
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return MISSING

    const now = Date.now()
    const byTag = new Map<string, number>()
    const byLink = new Map<string, NonNullable<TimeRecordSummaryOut['by_link']>[number]>()
    let totalSeconds = 0
    let runningCount = 0
    for (const record of snapshot.timeRecords) {
      const recordStart = Date.parse(record.started_at)
      const recordEnd = record.ended_at ? Date.parse(record.ended_at) : now
      const overlapStart = Math.max(recordStart, start)
      const overlapEnd = Math.min(recordEnd, end)
      if (
        !Number.isFinite(overlapStart) ||
        !Number.isFinite(overlapEnd) ||
        overlapEnd <= overlapStart
      )
        continue
      const seconds = Math.floor((overlapEnd - overlapStart) / 1000)
      if (seconds <= 0) continue

      totalSeconds += seconds
      if (record.ended_at == null) runningCount += 1
      const link = {
        resource_id: record.linked_resource_id,
        summary: record.linked_summary,
        component_type: record.linked_component_type,
        seconds: 0,
      }
      const linkKey = JSON.stringify([link.resource_id, link.summary, link.component_type])
      const linked = byLink.get(linkKey) ?? link
      linked.seconds += seconds
      byLink.set(linkKey, linked)

      const tags = tagsFromDescription(record.description)
      if (tags.length === 0) byTag.set('', (byTag.get('') ?? 0) + seconds)
      for (const tag of tags) byTag.set(tag, (byTag.get(tag) ?? 0) + seconds)
    }

    const value: TimeRecordSummaryOut = {
      start: startValue,
      end: endValue,
      total_seconds: totalSeconds,
      running_count: runningCount,
      by_tag: [...byTag.entries()]
        .sort(
          ([leftName, leftSeconds], [rightName, rightSeconds]) =>
            rightSeconds - leftSeconds || leftName.localeCompare(rightName),
        )
        .map(([name, seconds]) => ({ name: name || null, seconds })),
      by_link: [...byLink.values()].sort(
        (left, right) =>
          right.seconds - left.seconds || (left.resource_id ?? 0) - (right.resource_id ?? 0),
      ),
    }
    return { found: true, value }
  }
  const detail = /^\/(events|tasks|contacts)\/([^/]+)$/.exec(path)
  if (detail) {
    const key = decodeURIComponent(detail[2]!)
    const data =
      detail[1] === 'events'
        ? snapshot.eventDetails
        : detail[1] === 'tasks'
          ? snapshot.taskDetails
          : snapshot.contactDetails
    if (Object.hasOwn(data, key)) return { found: true, value: data[key] }
  }
  return MISSING
}
