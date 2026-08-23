import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, patchCalendar, type Collection } from '@/api/collections'
import CalendarCollectionNav from '@/components/calendar/CalendarCollectionNav.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchCalendars: vi.fn(),
    patchCalendar: vi.fn(),
  }
})

const fetchList = vi.mocked(fetchCalendars)
const patch = vi.mocked(patchCalendar)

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

async function mountNav(items: Collection[] = [collection()]): Promise<VueWrapper> {
  setActivePinia(createPinia())
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }],
  })
  await router.push('/')
  await router.isReady()
  const queryClient = createQueryClient()
  fetchList.mockResolvedValue({ items, next_cursor: null })
  const wrapper = mount(ShellSidebarProvider, {
    attachTo: document.body,
    slots: { default: CalendarCollectionNav },
    global: {
      plugins: [createPinia(), router, [VueQueryPlugin, { queryClient }]],
      stubs: { teleport: false },
    },
  })
  await vi.waitFor(() => {
    expect(wrapper.text()).toContain(items[0]?.name ?? 'Personal')
  })
  return wrapper
}

async function openMenu(wrapper: VueWrapper, name: string): Promise<void> {
  const row = wrapper.findAll('label').find((node) => node.text().includes(name))
  expect(row).toBeTruthy()
  await row!.trigger('contextmenu', { clientX: 12, clientY: 12, button: 2 })
  await flushPromises()
}

describe('CalendarCollectionNav', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
    patch.mockReset()
    fetchList.mockResolvedValue({ items: [collection()], next_cursor: null })
  })

  it('lists calendars without an inline manage link', async () => {
    const wrapper = await mountNav()
    expect(wrapper.text()).not.toContain('新建日历')
    expect(wrapper.text()).not.toContain('管理日历')
    expect(wrapper.find('a[href="/app/calendars"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows rename, color, and details on a local writable calendar', async () => {
    const wrapper = await mountNav()
    await openMenu(wrapper, 'Personal')
    await vi.waitFor(() => {
      expect(document.querySelector('[data-testid="collection-rename"]')).toBeTruthy()
    })
    expect(document.querySelector('[data-testid="collection-color"]')).toBeTruthy()
    expect(document.querySelector('[data-testid="collection-details"]')).toBeTruthy()
    document.querySelector<HTMLElement>('[data-testid="collection-details"]')?.click()
    await flushPromises()
    expect(wrapper.findComponent(CalendarCollectionNav).emitted('details')?.[0]?.[0]).toMatchObject({
      id: 1,
      name: 'Personal',
    })
    wrapper.unmount()
  })

  it('hides rename and color on generated, external, and readonly calendars', async () => {
    const wrapper = await mountNav([
      collection({ id: 2, name: 'Birthdays', source_type: 'generated', writable: false }),
      collection({ id: 3, name: 'Work', source_type: 'external', writable: true }),
      collection({ id: 4, name: 'Locked', source_type: 'local', writable: false }),
    ])
    for (const name of ['Birthdays', 'Work', 'Locked']) {
      await openMenu(wrapper, name)
      await vi.waitFor(() => {
        expect(document.querySelector('[data-testid="collection-details"]')).toBeTruthy()
      })
      expect(document.querySelector('[data-testid="collection-rename"]')).toBeNull()
      expect(document.querySelector('[data-testid="collection-color"]')).toBeNull()
    }
    wrapper.unmount()
  })

  it('renames via patchCalendar', async () => {
    patch.mockResolvedValue(collection({ name: 'Renamed' }))
    const wrapper = await mountNav()
    await openMenu(wrapper, 'Personal')
    await vi.waitFor(() => {
      expect(document.querySelector('[data-testid="collection-rename"]')).toBeTruthy()
    })
    document.querySelector<HTMLElement>('[data-testid="collection-rename"]')?.click()
    await flushPromises()
    await vi.waitFor(() => {
      expect(document.querySelector('#calendar-edit-name')).toBeTruthy()
    })
    const name = document.querySelector<HTMLInputElement>('#calendar-edit-name')
    const tz = document.querySelector<HTMLInputElement>('#calendar-edit-tz')
    expect(name).toBeTruthy()
    if (name) name.value = 'Renamed'
    name?.dispatchEvent(new Event('input', { bubbles: true }))
    if (tz) tz.value = 'Asia/Shanghai'
    tz?.dispatchEvent(new Event('input', { bubbles: true }))
    document
      .querySelector<HTMLFormElement>('[data-testid="calendar-rename-dialog"] form')
      ?.requestSubmit()
    await flushPromises()
    expect(patch).toHaveBeenCalledWith(1, { name: 'Renamed', calendar_timezone: 'Asia/Shanghai' })
    wrapper.unmount()
  })

  it('recolors via patchCalendar', async () => {
    patch.mockResolvedValue(collection({ color: '#e11d48' }))
    const wrapper = await mountNav()
    await openMenu(wrapper, 'Personal')
    await vi.waitFor(() => {
      expect(document.querySelector('[data-testid="collection-color"]')).toBeTruthy()
    })
    document.querySelector<HTMLElement>('[data-testid="collection-color"]')?.click()
    await flushPromises()
    await vi.waitFor(() => {
      expect(document.querySelector('[data-testid="calendar-color-preset"]')).toBeTruthy()
    })
    document.querySelector<HTMLElement>('[data-testid="calendar-color-preset"]')?.click()
    await flushPromises()
    expect(patch).toHaveBeenCalledWith(1, { color: '#e11d48' })
    wrapper.unmount()
  })
})
