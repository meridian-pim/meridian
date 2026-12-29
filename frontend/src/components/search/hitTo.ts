import type { RouteLocationRaw } from 'vue-router'

import type { PluginSearchHitOut, SearchHitOut } from '@/api/search'
import { calendarQuery, parseCalendarDate, parseCalendarEventId } from '@/components/calendar/date'
import { eventDayKey, formatYmdInZone, todayInZone } from '@/lib/datetime'

export type SearchHitLocation = {
  name: string
  params?: Record<string, string>
  query?: { view?: string; date?: string; id?: string }
}

/** 搜索结果跳到对应视图。事件带上 `id`，date 按用户时区的锚点日。 */
export function hitTo(hit: SearchHitOut, timeZone = 'UTC'): SearchHitLocation {
  if (hit.kind === 'contact') {
    return { name: 'app-contacts', params: { id: String(hit.id) } }
  }
  if (hit.kind === 'task') {
    return { name: 'app-tasks', query: { id: String(hit.id) } }
  }
  if (hit.kind === 'time_record') {
    const date = hit.instance_start
      ? formatYmdInZone(new Date(hit.instance_start), timeZone)
      : todayInZone(timeZone)
    return { name: 'app-time', query: { date, id: String(hit.id) } }
  }
  const eventId = parseCalendarEventId(hit.id)
  // ponytail: SearchHitOut has no is_all_day; DATE vs datetime via `T`. Use the field when the API adds it.
  const date = hit.instance_start
    ? parseCalendarDate(eventDayKey(hit.instance_start, !hit.instance_start.includes('T'), timeZone))
    : null
  if (date) {
    return { name: 'app-calendar', query: calendarQuery('day', date, eventId) }
  }
  if (eventId != null) {
    return { name: 'app-calendar', query: { view: 'day', id: String(eventId) } }
  }
  return { name: 'app-calendar', query: { view: 'day' } }
}

/** 插件命中：只接受单斜杠站内路径；``//`` 是协议相对 URL，不能当 RouterLink。 */
export function pluginHitTo(hit: PluginSearchHitOut): RouteLocationRaw {
  const href = hit.href?.trim()
  if (href && href.startsWith('/') && !href.startsWith('//')) return href
  return { name: 'app-plugin-settings-detail', params: { id: hit.plugin_id } }
}
