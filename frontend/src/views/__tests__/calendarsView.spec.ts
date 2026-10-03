import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  createCalendar,
  deleteCalendar,
  fetchCalendars,
  patchCalendar,
  type Collection,
} from '@/api/collections'
import { discoverDavCalendars, importDavCalendar } from '@/api/davImport'
import { confirm } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import CalendarsView from '@/views/app/CalendarsView.vue'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchCalendars: vi.fn(),
    createCalendar: vi.fn(),
    patchCalendar: vi.fn(),
    deleteCalendar: vi.fn(),
  }
})

vi.mock('@/api/davImport', () => ({
  discoverDavCalendars: vi.fn(),
  importDavCalendar: vi.fn(),
}))

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn() }
})

const fetchList = vi.mocked(fetchCalendars)
const create = vi.mocked(createCalendar)
const patch = vi.mocked(patchCalendar)
const remove = vi.mocked(deleteCalendar)
const discover = vi.mocked(discoverDavCalendars)
const importDav = vi.mocked(importDavCalendar)
const confirmMock = vi.mocked(confirm)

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
    calendar_timezone: null,
    writable: true,
    etag: null,
    sync_seq: 1,
    dav_url: '/dav/calendars/u/personal/',
    compat_url: '/caldav/u/personal/',
    resource_count: 3,
    ...over,
  }
}

async function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-calendars' })
  await router.isReady()
  const wrapper = mount(CalendarsView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false },
    },
  })
  await flushPromises()
  return wrapper
}

describe('CalendarsView', () => {
  beforeEach(() => {
    fetchList.mockReset()
    create.mockReset()
    patch.mockReset()
    remove.mockReset()
    discover.mockReset()
    importDav.mockReset()
    confirmMock.mockReset()
    confirmMock.mockResolvedValue(true)
    fetchList.mockResolvedValue({
      items: [
        collection(),
        collection({
          id: 2,
          slug: 'birthdays',
          name: 'Birthdays',
          source_type: 'generated',
          writable: false,
          resource_count: 1,
        }),
      ],
      next_cursor: null,
    })
  })

  it('opens dav import dialog and discovers remote calendars', async () => {
    discover.mockResolvedValue({
      calendars: [
        {
          href: '/calendars/work/',
          display_name: 'Work',
          components: ['VEVENT'],
        },
      ],
    })
    const wrapper = await mountView()
    await wrapper.get('[data-testid="calendar-dav-import"]').trigger('click')
    await flushPromises()
    await nextTick()
    expect(document.body.querySelector('[data-testid="dav-import-dialog"]')).toBeTruthy()
    const url = document.body.querySelector<HTMLInputElement>('[data-testid="dav-import-url"]')
    expect(url).toBeTruthy()
    url!.value = 'https://dav.example/cal/'
    url!.dispatchEvent(new Event('input', { bubbles: true }))
    await flushPromises()
    await nextTick()
    document.body.querySelector<HTMLButtonElement>('[data-testid="dav-import-discover"]')?.click()
    await flushPromises()
    expect(discover).toHaveBeenCalledWith({
      base_url: 'https://dav.example/cal/',
      username: null,
      password: null,
    })
    wrapper.unmount()
  })

  it('recolors immediately and hides rename on generated', async () => {
    patch.mockResolvedValue(collection({ color: '#e11d48' }))
    const wrapper = await mountView()
    const rows = wrapper.findAll('[data-testid="calendar-row"]')
    expect(rows[0]?.find('[data-testid="calendar-rename"]').exists()).toBe(true)
    expect(rows[1]?.find('[data-testid="calendar-rename"]').exists()).toBe(false)
    expect(rows[1]?.find('[data-testid="calendar-delete"]').exists()).toBe(true)
    await rows[0]?.get('[data-testid="calendar-color"]').trigger('click')
    await flushPromises()
    const preset = document.querySelector<HTMLElement>('[data-testid="calendar-color-preset"]')
    expect(preset).toBeTruthy()
    preset?.click()
    await flushPromises()
    expect(patch).toHaveBeenCalledWith(1, { color: '#e11d48' })
    wrapper.unmount()
  })

  it('force-deletes generated calendars after warning confirm', async () => {
    remove.mockResolvedValue(undefined)
    const wrapper = await mountView()
    const rows = wrapper.findAll('[data-testid="calendar-row"]')
    await rows[1]?.get('[data-testid="calendar-delete"]').trigger('click')
    await flushPromises()
    expect(confirmMock).toHaveBeenCalled()
    const args = confirmMock.mock.calls[0]?.[0] as { description?: string }
    expect(String(args?.description ?? '')).toMatch(/插件|plugin/i)
    expect(remove).toHaveBeenCalledWith(2, { force: true })
    wrapper.unmount()
  })
})
