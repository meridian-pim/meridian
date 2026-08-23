import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import {
  createAddressbook,
  deleteAddressbook,
  fetchAddressbooks,
  patchAddressbook,
  type Collection,
} from '@/api/collections'
import { confirm } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import AddressbooksView from '@/views/app/AddressbooksView.vue'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchAddressbooks: vi.fn(),
    createAddressbook: vi.fn(),
    patchAddressbook: vi.fn(),
    deleteAddressbook: vi.fn(),
  }
})

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn() }
})

const fetchList = vi.mocked(fetchAddressbooks)
const create = vi.mocked(createAddressbook)
const patch = vi.mocked(patchAddressbook)
const remove = vi.mocked(deleteAddressbook)
const confirmMock = vi.mocked(confirm)

function collection(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
    type: 'addressbook',
    slug: 'contacts',
    name: 'Contacts',
    description: null,
    color: '#2563eb',
    display_order: 0,
    source_type: 'local',
    supported_components: ['VCARD'],
    calendar_timezone: null,
    writable: true,
    etag: null,
    sync_seq: 1,
    dav_url: '/dav/addressbooks/u/contacts/',
    compat_url: '/carddav/u/contacts/',
    resource_count: 3,
    ...over,
  }
}

async function mountView() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-addressbooks' })
  await router.isReady()
  const wrapper = mount(AddressbooksView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false },
    },
  })
  await flushPromises()
  return wrapper
}

describe('AddressbooksView', () => {
  beforeEach(() => {
    fetchList.mockReset()
    create.mockReset()
    patch.mockReset()
    remove.mockReset()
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

  it('recolors immediately and hides rename on generated', async () => {
    patch.mockResolvedValue(collection({ color: '#e11d48' }))
    const wrapper = await mountView()
    const rows = wrapper.findAll('[data-testid="addressbook-row"]')
    expect(rows[0]?.find('[data-testid="addressbook-rename"]').exists()).toBe(true)
    expect(rows[1]?.find('[data-testid="addressbook-rename"]').exists()).toBe(false)
    expect(rows[1]?.find('[data-testid="addressbook-delete"]').exists()).toBe(false)
    await rows[0]?.get('[data-testid="addressbook-color"]').trigger('click')
    await flushPromises()
    const preset = document.querySelector<HTMLElement>('[data-testid="calendar-color-preset"]')
    expect(preset).toBeTruthy()
    preset?.click()
    await flushPromises()
    expect(patch).toHaveBeenCalledWith(1, { color: '#e11d48' })
    wrapper.unmount()
  })
})
