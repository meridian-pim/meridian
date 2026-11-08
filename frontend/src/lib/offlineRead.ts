import type { EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { dayBoundsIso, formatYmdInZone, todayInZone } from '@/lib/datetime'
import type { OfflineSnapshot } from '@/lib/offlineStore'
import { normalizeTagName } from '@/lib/tags'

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
  if (path === '/events')
    return page(snapshot.events.filter((item) => occurrenceMatches(item, params, zone)))
  if (path === '/tasks') {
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
