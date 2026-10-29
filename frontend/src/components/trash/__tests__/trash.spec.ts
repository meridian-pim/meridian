import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchTrash, restoreTrashEntry, type TrashEntryOut } from '@/api/trash'
import TrashList from '@/components/trash/TrashList.vue'
import TrashView from '@/views/app/TrashView.vue'
import { i18n } from '@/i18n'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import { useAuthStore } from '@/stores/auth'

const { confirmFn } = vi.hoisted(() => ({ confirmFn: vi.fn() }))

vi.mock('@/api/trash', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/trash')>()
  return { ...actual, fetchTrash: vi.fn(), restoreTrashEntry: vi.fn() }
})

vi.mock('@/composables/useConfirm', () => ({
  confirm: confirmFn,
  useConfirm: () => ({ confirm: confirmFn }),
}))

const fetchTrashMock = vi.mocked(fetchTrash)
const restoreMock = vi.mocked(restoreTrashEntry)

function entry(over: Partial<TrashEntryOut> & Pick<TrashEntryOut, 'id' | 'type'>): TrashEntryOut {
  return {
    title: null,
    uid: null,
    href: `/dav/x/${over.id}`,
    collection_id: 1,
    deleted_at: '2026-08-18T12:00:00+00:00',
    etag: '"e"',
    ...over,
  }
}

describe('TrashView unusual types', () => {
  beforeEach(() => {
    fetchTrashMock.mockReset()
    restoreMock.mockReset()
    confirmFn.mockReset()
    confirmFn.mockResolvedValue(true)
  })

  it('渲染 journal/other 条目，确认后可以恢复', async () => {
    fetchTrashMock.mockResolvedValue({
      items: [
        entry({ id: 11, type: 'journal', title: '日记草稿' }),
        entry({ id: 12, type: 'other', title: null }),
      ],
      next_cursor: null,
    })
    restoreMock.mockResolvedValue({ id: 11, href: '/dav/x/11', etag: '"n"', uid: 'u' })

    const pinia = createPinia()
    setActivePinia(pinia)
    const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
    await router.push({ name: 'app-trash' })
    await router.isReady()
    const queryClient = createQueryClient()
    const wrapper = mount(TrashView, {
      global: { plugins: [pinia, router, [VueQueryPlugin, { queryClient }]] },
    })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('日记')
    expect(text).toContain('其它')
    expect(text).toContain('日记草稿')
    expect(text).toContain('无标题')
    expect(wrapper.get('[data-kind="journal"]').text()).toContain('日记草稿')
    expect(wrapper.get('[data-kind="other"]').text()).toContain('无标题')

    await wrapper.get('[data-kind="journal"]').get('button').trigger('click')
    await flushPromises()

    expect(confirmFn).toHaveBeenCalled()
    const confirmArg = confirmFn.mock.calls[0]?.[0] as { title?: string }
    expect(confirmArg.title).toContain('日记草稿')
    expect(restoreMock).toHaveBeenCalledWith('journal', 11)

    await wrapper.get('[data-kind="other"]').get('button').trigger('click')
    await flushPromises()
    expect(restoreMock).toHaveBeenCalledWith('other', 12)
    wrapper.unmount()
  })
})

describe('TrashList timezone', () => {
  it('formats deleted_at in the user default timezone', () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    const auth = useAuthStore()
    auth.applySession({
      user: {
        id: 1,
        username: 'loong',
        display_name: 'Loong',
        email: null,
        is_admin: false,
        default_tzid: 'Asia/Shanghai',
        week_start: 1,
        calendar_overlap_mode: 'overlay',
      },
      csrf_token: 'csrf',
    })

    const deletedAt = '2026-08-19T16:00:00+00:00'
    const wrapper = mount(TrashList, {
      props: {
        items: [entry({ id: 3, type: 'event', title: 'Standup', deleted_at: deletedAt })],
      },
      global: { plugins: [pinia] },
    })

    const shanghai = new Intl.DateTimeFormat(i18n.global.locale.value, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'Asia/Shanghai',
    }).format(new Date(deletedAt))
    const withoutTz = new Intl.DateTimeFormat(i18n.global.locale.value, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(new Date(deletedAt))
    const text = wrapper.text()

    expect(text).toContain(shanghai)
    if (shanghai !== withoutTz) {
      expect(text).not.toContain(withoutTz)
    }

    wrapper.unmount()
  })
})
