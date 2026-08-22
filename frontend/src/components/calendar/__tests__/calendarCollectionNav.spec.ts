import { mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchCalendars: vi.fn(),
  }
})

const fetchList = vi.mocked(fetchCalendars)

function collection(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'calendar',
    slug: 'calendar',
    name: 'Personal',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VEVENT', 'VTODO'],
    calendar_timezone: null,
    writable: true,
    etag: null,
    sync_seq: 1,
    dav_url: '/dav/calendars/u/calendar/',
    compat_url: '/caldav/u/calendar/',
    resource_count: 0,
    ...over,
  }
}

async function mountNav(): Promise<VueWrapper> {
  setActivePinia(createPinia())
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/app/calendars', name: 'app-calendars', component: { template: '<div />' } },
    ],
  })
  await router.push('/')
  await router.isReady()
  const queryClient = createQueryClient()
  const wrapper = mount(ShellSidebarProvider, {
    attachTo: document.body,
    slots: { default: CalendarCollectionNav },
    global: {
      plugins: [createPinia(), router, [VueQueryPlugin, { queryClient }]],
      stubs: { teleport: false },
    },
  })
  await vi.waitFor(() => {
    expect(wrapper.text()).toContain('Personal')
  })
  return wrapper
}

describe('CalendarCollectionNav', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
    fetchList.mockResolvedValue({ items: [collection()], next_cursor: null })
  })

  it('links to calendar management instead of creating inline', async () => {
    const wrapper = await mountNav()
    expect(wrapper.text()).not.toContain('新建日历')
    const link = wrapper.find('a[href="/app/calendars"]')
    expect(link.exists()).toBe(true)
    expect(link.text()).toContain('管理日历')
    wrapper.unmount()
  })
})
