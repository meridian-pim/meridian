import { nextTick } from 'vue'
import { mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import {
  deleteAdminCollection,
  fetchAdminCollections,
  restoreAdminCollection,
  type AdminCollectionOut,
} from '@/api/admin'
import { ApiError } from '@/api/client'
import CollectionsPanel from '@/components/admin/CollectionsPanel.vue'
import { confirm } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'

const { toastError, toastSuccess } = vi.hoisted(() => ({
  toastError: vi.fn(),
  toastSuccess: vi.fn(),
}))

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminCollections: vi.fn(),
    deleteAdminCollection: vi.fn(),
    restoreAdminCollection: vi.fn(),
  }
})

vi.mock('@/composables/useConfirm', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/composables/useConfirm')>()
  return { ...actual, confirm: vi.fn() }
})

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: toastSuccess,
    error: toastError,
    warning: vi.fn(),
    info: vi.fn(),
    conflict: vi.fn(),
    undo: vi.fn(),
  }),
}))

const fetchList = vi.mocked(fetchAdminCollections)
const deleteCollection = vi.mocked(deleteAdminCollection)
const restoreCollection = vi.mocked(restoreAdminCollection)
const confirmMock = vi.mocked(confirm)

function collection(over: Partial<AdminCollectionOut> = {}): AdminCollectionOut {
  return {
    id: 1,
    user_id: 1,
    owner_username: 'e2e',
    type: 'calendar',
    slug: 'personal',
    name: 'Personal',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VEVENT'],
    calendar_timezone: null,
    writable: true,
    sync_seq: 1,
    dav_url: '/dav/calendars/e2e/personal/',
    compat_url: '/caldav/e2e/personal/',
    resource_count: 2,
    created_at: '2026-08-19T00:00:00.000Z',
    deleted_at: null,
    ...over,
  }
}

async function mountPanel(): Promise<VueWrapper> {
  setActivePinia(createPinia())
  const queryClient = createQueryClient()
  const wrapper = mount(CollectionsPanel, {
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient }]],
    },
  })
  await vi.waitFor(() => {
    expect(fetchList).toHaveBeenCalled()
  })
  await nextTick()
  return wrapper
}

describe('CollectionsPanel delete/restore', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchList.mockReset()
    deleteCollection.mockReset()
    restoreCollection.mockReset()
    confirmMock.mockReset()
    toastError.mockReset()
    toastSuccess.mockReset()
    confirmMock.mockResolvedValue(true)
    deleteCollection.mockResolvedValue(undefined)
    restoreCollection.mockResolvedValue(collection())
    fetchList.mockResolvedValue({
      items: [
        collection(),
        collection({
          id: 2,
          name: 'Old',
          slug: 'old',
          deleted_at: '2026-08-18T00:00:00.000Z',
        }),
      ],
      next_cursor: null,
    })
  })

  it('存活行有删除、已删除行有恢复且带已删除标记', async () => {
    const wrapper = await mountPanel()
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('Personal')
      expect(wrapper.text()).toContain('Old')
    })
    expect(wrapper.text()).toContain('已删除')
    const deleteBtn = wrapper.findAll('button').find((btn) => btn.text() === '删除')
    const restoreBtn = wrapper.findAll('button').find((btn) => btn.text() === '恢复')
    expect(deleteBtn).toBeTruthy()
    expect(restoreBtn).toBeTruthy()
    wrapper.unmount()
  })

  it('删除走确认框并调用 DELETE /admin/collections/{id}', async () => {
    const wrapper = await mountPanel()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Personal'))
    const deleteBtn = wrapper.findAll('button').find((btn) => btn.text() === '删除')
    await deleteBtn?.trigger('click')
    await vi.waitFor(() => {
      expect(confirmMock).toHaveBeenCalled()
      expect(deleteCollection).toHaveBeenCalledWith(1)
    })
    expect(toastSuccess).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('恢复只打已删除行，slug 冲突用错误信封展示', async () => {
    restoreCollection.mockRejectedValue(new ApiError(409, 'conflict', 'slug 已被占用，无法恢复'))
    const wrapper = await mountPanel()
    await vi.waitFor(() => expect(wrapper.text()).toContain('Old'))
    const restoreBtn = wrapper.findAll('button').find((btn) => btn.text() === '恢复')
    await restoreBtn?.trigger('click')
    await vi.waitFor(() => {
      expect(restoreCollection).toHaveBeenCalledWith(2)
      expect(toastError).toHaveBeenCalledWith('slug 已被占用，无法恢复')
    })
    expect(wrapper.text()).toContain('Old')
    expect(wrapper.text()).toContain('已删除')
    wrapper.unmount()
  })
})
