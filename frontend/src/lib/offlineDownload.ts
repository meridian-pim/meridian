import { api, type Page } from '@/api/client'
import { fetchAddressbooks, fetchCalendars } from '@/api/collections'
import { fetchContact, fetchContacts } from '@/api/contacts'
import { fetchEvent, fetchEventOccurrences } from '@/api/events'
import { fetchHighlights } from '@/api/highlights'
import { fetchTags } from '@/api/tags'
import { fetchTask, fetchTasks } from '@/api/tasks'
import { fetchTimeRecords } from '@/api/time'
import type { AuthSession, CurrentUser, SyncSettings } from '@/api/types'
import { addDaysYmd, dayBoundsIso, todayInZone } from '@/lib/datetime'
import { offlineGeneration, writeOfflineSnapshot, type OfflineSnapshot } from '@/lib/offlineStore'

type Window = { start: string; end: string }
type Days = { before: number; after: number }

function windowFor(user: CurrentUser, days: Days): Window {
  const today = todayInZone(user.default_tzid)
  return dayBoundsIso(
    addDaysYmd(today, -days.before),
    user.default_tzid,
    days.before + days.after + 1,
  )
}

async function allPages<T>(load: (cursor?: string) => Promise<Page<T>>): Promise<T[]> {
  const items: T[] = []
  let cursor: string | undefined
  do {
    const page = await load(cursor)
    items.push(...page.items)
    cursor = page.next_cursor ?? undefined
  } while (cursor)
  return items
}

async function details<T>(
  ids: readonly (number | string)[],
  load: (id: number | string) => Promise<T>,
): Promise<Record<string, T>> {
  const result: Record<string, T> = Object.create(null) as Record<string, T>
  const unique = [...new Set(ids.map(String))]
  // 限制并发，避免大量详情占满浏览器连接或服务端数据库连接池。
  for (let offset = 0; offset < unique.length; offset += 4) {
    const batch = unique.slice(offset, offset + 4)
    const values = await Promise.all(batch.map((id) => load(id)))
    for (let index = 0; index < batch.length; index += 1) {
      const id = batch[index]
      const value = values[index]
      if (id !== undefined && value !== undefined) result[id] = value
    }
  }
  return result
}

/** 按账号偏好下载完整快照；所有请求成功后才原子替换本机旧数据。 */
export async function downloadOfflineData(
  user: CurrentUser,
  settings: SyncSettings,
  signal?: AbortSignal,
): Promise<void> {
  const generation = offlineGeneration()
  if (!settings.page_cache || !settings.data_cache) throw new Error('离线数据缓存未启用')
  const eventWindow = windowFor(user, settings.events ?? { before: 3, after: 5 })
  const taskWindow = windowFor(user, settings.tasks ?? { before: 3, after: 5 })
  const eventDetailWindow = windowFor(user, settings.event_details ?? { before: 1, after: 2 })
  const taskDetailWindow = windowFor(user, settings.task_details ?? { before: 1, after: 2 })
  const timeWindow = {
    start: eventWindow.start < taskWindow.start ? eventWindow.start : taskWindow.start,
    end: eventWindow.end > taskWindow.end ? eventWindow.end : taskWindow.end,
  }
  const taskPages = async (window: Window) => {
    const load = (view: 'all' | 'completed') =>
      allPages((cursor) =>
        fetchTasks({ ...window, view, include_undated: true, limit: 200, cursor }, signal, true),
      )
    // “all” 接口默认排除已完成项，需单独下载完成视图。
    const [active, completed] = await Promise.all([load('all'), load('completed')])
    return [...active, ...completed]
  }
  const [events, tasks, contacts] = await Promise.all([
    fetchEventOccurrences(eventWindow, signal, true),
    taskPages(taskWindow),
    allPages((cursor) => fetchContacts({ limit: 200, cursor }, signal, true)),
  ])
  const [calendars, addressbooks, tags] = await Promise.all([
    fetchCalendars(signal, true),
    fetchAddressbooks(signal, true),
    fetchTags(signal, true),
  ])
  const [highlights, timeRecords] = await Promise.all([
    allPages((cursor) => fetchHighlights({ ...eventWindow, limit: 200, cursor }, signal, true)),
    fetchTimeRecords(timeWindow, signal, true),
  ])
  const [eventDetailsWindow, taskDetailsWindow] = await Promise.all([
    fetchEventOccurrences(eventDetailWindow, signal, true),
    taskPages(taskDetailWindow),
  ])
  const eventDetails = await details(
    eventDetailsWindow.map((item) => item.id),
    (id) => fetchEvent(id, signal, true),
  )
  const taskDetails = await details(
    taskDetailsWindow.map((item) => item.id),
    (id) => fetchTask(id, signal, true),
  )
  const contactDetails = settings.contact_details
    ? await details(
        contacts.map((item) => item.id),
        (id) => fetchContact(id, signal, true),
      )
    : {}
  const snapshot: OfflineSnapshot = {
    user: JSON.parse(JSON.stringify(user)) as CurrentUser,
    savedAt: Date.now(),
    eventWindow,
    taskWindow,
    events,
    tasks,
    contacts,
    calendars,
    addressbooks,
    tags,
    highlights,
    timeRecords,
    eventDetails,
    taskDetails,
    contactDetails,
  }
  signal?.throwIfAborted()
  // 下载过程中 cookie 可能在其他标签页切换账号；保存前再次核验身份与偏好。
  const session = await api.get<AuthSession>('/auth/me', {
    signal,
    networkOnly: true,
    skipUnauthorizedHandler: true,
    expectedUser: user.id,
  })
  if (
    session.user.id !== user.id ||
    JSON.stringify(session.user.sync_settings) !== JSON.stringify(settings)
  ) {
    throw new Error('账号或同步设置已变化，请重新同步')
  }
  await writeOfflineSnapshot(snapshot, generation)
}
