import { mount, DOMWrapper, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { createCalendar, fetchCalendars, type Collection } from '@/api/collections'
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchCalendars: vi.fn(),
    createCalendar: vi.fn(),
  }
})

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
    conflict: vi.fn(),
    undo: vi.fn(),
  }),
}))

const fetchList = vi.mocked(fetchCalendars)
const create = vi.mocked(createCalendar)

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
  const queryClient = createQueryClient()
  const wrapper = mount(ShellSidebarProvider, {
    attachTo: document.body,
    slots: { default: CalendarCollectionNav },
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient }]],
      stubs: { teleport: false },
    },
  })
  await vi.waitFor(() => {
    expect(wrapper.text()).toContain('Personal')
  })
  return wrapper
}

describe('CalendarCollectionNav create', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
    create.mockReset()
    fetchList.mockResolvedValue({ items: [collection()], next_cursor: null })
    create.mockResolvedValue(collection({ id: 9, slug: 'school', name: 'School' }))
  })

  it('submits the name to POST /calendars', async () => {
    const wrapper = await mountNav()
    const open = wrapper.findAll('button').find((btn) => btn.text().includes('新建日历'))
    expect(open).toBeTruthy()
    await open?.trigger('click')
    const input = await vi.waitFor(() => {
      const el = document.querySelector<HTMLInputElement>('#new-calendar-name')
      expect(el).toBeTruthy()
      return new DOMWrapper(el!)
    })
    await input.setValue('School')
    const form = document.querySelector('form')
    expect(form).toBeTruthy()
    await new DOMWrapper(form!).trigger('submit')
    await vi.waitFor(() => {
      expect(create).toHaveBeenCalledWith({ name: 'School' })
    })
    wrapper.unmount()
  })
})
