import { mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchAddressbooks, type Collection } from '@/api/collections'
import AddressbookCollectionNav from '@/components/contacts/AddressbookCollectionNav.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return {
    ...actual,
    fetchAddressbooks: vi.fn(),
  }
})

const fetchList = vi.mocked(fetchAddressbooks)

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

describe('AddressbookCollectionNav', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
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
})
