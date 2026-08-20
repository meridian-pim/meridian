import type { SearchHitOut } from '@/api/search'
import { calendarQuery, parseCalendarDate, parseCalendarEventId } from '@/components/calendar/date'

export type SearchHitLocation = {
  name: string
  params?: Record<string, string>
  query?: { view?: string; date?: string; id?: string }
}

/** 搜索结果跳到对应视图。事件带上 `id`，date 仍按 instance_start 的锚点日。 */
export function hitTo(hit: SearchHitOut): SearchHitLocation {
  if (hit.kind === 'contact') {
    return { name: 'app-contacts', params: { id: String(hit.id) } }
  }
  if (hit.kind === 'task') {
    return { name: 'app-tasks', query: { id: String(hit.id) } }
  }
  const eventId = parseCalendarEventId(hit.id)
  const date = hit.instance_start ? parseCalendarDate(hit.instance_start.slice(0, 10)) : null
  if (date) {
    return { name: 'app-calendar', query: calendarQuery('day', date, eventId) }
  }
  if (eventId != null) {
    return { name: 'app-calendar', query: { view: 'day', id: String(eventId) } }
  }
  return { name: 'app-calendar', query: { view: 'day' } }
}
