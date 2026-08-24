import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchAddressbooks, patchAddressbook, type Collection } from '@/api/collections'
import AddressbookCollectionNav from '@/components/contacts/AddressbookCollectionNav.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchAddressbooks: vi.fn(),
    patchAddressbook: vi.fn(),
  }
})

const fetchList = vi.mocked(fetchAddressbooks)
const patch = vi.mocked(patchAddressbook)

function collection(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'addressbook',
    slug: 'contacts',
    name: 'Personal',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: [],
    calendar_timezone: null,
    writable: true,
    etag: null,
    sync_seq: 1,
    dav_url: '/dav/addressbooks/u/contacts/',
    compat_url: '/carddav/u/contacts/',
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
    slots: { default: AddressbookCollectionNav },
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

describe('AddressbookCollectionNav', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
    patch.mockReset()
    fetchList.mockResolvedValue({ items: [collection()], next_cursor: null })
  })

  it('lists address books without an inline manage link', async () => {
    const wrapper = await mountNav([
      collection(),
      collection({ id: 2, name: 'Work', slug: 'work' }),
    ])
    expect(wrapper.text()).toContain('Personal')
    expect(wrapper.text()).toContain('Work')
    expect(wrapper.text()).not.toContain('通讯录管理')
    expect(wrapper.text()).not.toContain('新建')
    expect(wrapper.find('a[href="/app/addressbooks"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('shows rename and color on a local writable addressbook', async () => {
    const wrapper = await mountNav()
    await openMenu(wrapper, 'Personal')
    await vi.waitFor(() => {
      expect(document.querySelector('[data-testid="collection-rename"]')).toBeTruthy()
    })
    expect(document.querySelector('[data-testid="collection-color"]')).toBeTruthy()
    wrapper.unmount()
  })

  it('hides rename and color on readonly addressbooks', async () => {
    const wrapper = await mountNav([
      collection({ id: 2, name: 'ReadOnly', source_type: 'external', writable: false }),
    ])
    await openMenu(wrapper, 'ReadOnly')
    await flushPromises()
    expect(document.querySelector('[data-testid="collection-rename"]')).toBeNull()
    expect(document.querySelector('[data-testid="collection-color"]')).toBeNull()
    wrapper.unmount()
  })

  it('renames via patchAddressbook', async () => {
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
    expect(name).toBeTruthy()
    if (name) name.value = 'Renamed'
    name?.dispatchEvent(new Event('input', { bubbles: true }))
    document
      .querySelector<HTMLFormElement>('[data-testid="calendar-rename-dialog"] form')
      ?.requestSubmit()
    await flushPromises()
    expect(patch).toHaveBeenCalledWith(1, { name: 'Renamed' })
    wrapper.unmount()
  })

  it('recolors via patchAddressbook', async () => {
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
