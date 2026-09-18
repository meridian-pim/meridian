import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { api } from '@/api/client'
import { fetchCalendars, type Collection } from '@/api/collections'
import type { EventOccurrenceOut } from '@/api/events'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import AppLayout from '@/layouts/AppLayout.vue'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return { ...actual, fetchTasks: vi.fn() }
})

const fetchList = vi.mocked(fetchCalendars)
const fetchTasksMock = vi.mocked(fetchTasks)

function collection(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'calendar',
    slug: 'personal',
    name: 'Personal',
    description: null,
    color: '#2563eb',
    display_order: 0,
    source_type: 'local',
    supported_components: ['VEVENT', 'VTODO'],
    calendar_timezone: 'Asia/Shanghai',
    writable: true,
    etag: null,
    sync_seq: 1,
    dav_url: '/dav/calendars/u/personal/',
    compat_url: '/caldav/u/personal/',
    resource_count: 3,
    ...over,
  }
}

function eventOcc(over: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 11,
    uid: 'e1',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21T01:00:00.000Z',
    instance_end: '2026-08-21T02:00:00.000Z',
    summary: 'Team sync',
    status: 'CONFIRMED',
    tags: [],
    etag: '"e1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'Asia/Shanghai',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Personal',
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

function taskOcc(over: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 21,
    uid: 't1',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-22T00:00:00.000Z',
    instance_end: null,
    summary: 'Buy milk',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"t1"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-22',
    priority: null,
    percent_complete: null,
    collection_name: 'Personal',
    collection_color: null,
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

const personal = collection()
const work = collection({ id: 2, slug: 'work', name: 'Work', source_type: 'external', writable: false })
const allEvents = [
  eventOcc(),
  eventOcc({ id: 12, collection_id: 2, summary: 'Work standup', collection_name: 'Work' }),
]
const allTasks = [
  taskOcc(),
  taskOcc({ id: 22, collection_id: 2, summary: 'File taxes', collection_name: 'Work' }),
]

function desktopMedia(): void {
  window.matchMedia = vi.fn((query: string) => ({
    matches: query.includes('min-width: 768px'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia
}

async function mountLayout(): Promise<VueWrapper> {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [appRoutes],
  })
  await router.push('/app/tasks')
  await router.isReady()
  const pinia = createPinia()
  setActivePinia(pinia)
  const wrapper = mount(AppLayout, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false, RouterView: { template: '<div />' } },
    },
  })
  await vi.waitFor(() => {
    expect(wrapper.text()).toContain('Personal')
  })
  return wrapper
}

async function openDetails(wrapper: VueWrapper, name: string): Promise<void> {
  const row = wrapper.findAll('label').find((node) => node.text().includes(name))
  expect(row).toBeTruthy()
  await row!.trigger('contextmenu', { clientX: 12, clientY: 12, button: 2 })
  await flushPromises()
  await vi.waitFor(() => {
    expect(document.querySelector('[data-testid="collection-details"]')).toBeTruthy()
  })
  document.querySelector<HTMLElement>('[data-testid="collection-details"]')?.click()
  await flushPromises()
}

describe('CollectionDetail', { timeout: 15_000 }, () => {
  beforeEach(() => {
    desktopMedia()
    fetchList.mockReset()
    fetchTasksMock.mockReset()
    fetchList.mockResolvedValue({ items: [personal, work], next_cursor: null })
    fetchTasksMock.mockImplementation(async (query) => {
      const ids = query.calendars ?? []
      return {
        items: allTasks.filter((item) => ids.includes(item.collection_id)),
        next_cursor: null,
      }
    })
    vi.spyOn(api, 'get').mockImplementation(async (path, options) => {
      if (path !== '/events') throw new Error(`unexpected ${path}`)
      const ids = (options?.query?.calendars as number[] | undefined) ?? []
      return {
        items: allEvents.filter((item) => ids.includes(item.collection_id)),
        next_cursor: null,
      }
    })
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('查看详情 opens this collection only and close clears', async () => {
    const wrapper = await mountLayout()
    expect(wrapper.find('[data-testid="collection-detail"]').exists()).toBe(false)

    await openDetails(wrapper, 'Personal')
    const panel = await vi.waitFor(() => wrapper.get('[data-testid="collection-detail"]'))
    expect(panel.text()).toContain('Personal')
    expect(panel.text()).toContain('本机')
    expect(panel.text()).toContain('Team sync')
    expect(panel.text()).toContain('Buy milk')
    expect(panel.text()).not.toContain('Work standup')
    expect(panel.text()).not.toContain('File taxes')

    const close = panel.findAll('button').find((btn) => btn.text() === '关闭')
    expect(close).toBeTruthy()
    await close!.trigger('click')
    await vi.waitFor(() => {
      expect(wrapper.find('[data-testid="collection-detail"]').exists()).toBe(false)
    })
    wrapper.unmount()
  })
})
