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

  it('跨页合并同日，禁止恢复 journal/other，保留事件恢复', async () => {
    fetchTrashMock
      .mockResolvedValueOnce({
        items: [
          entry({ id: 11, type: 'journal', title: '日记草稿' }),
          entry({ id: 12, type: 'other', title: null }),
        ],
        next_cursor: 'page2',
      })
      .mockResolvedValue({
        items: [entry({ id: 12, type: 'other' }), entry({ id: 13, type: 'event', title: '会议' })],
        next_cursor: null,
      })
    restoreMock.mockResolvedValue({ id: 13, href: '/dav/x/13', etag: '"n"', uid: 'u' })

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

    expect(wrapper.find('[data-kind="journal"] button').exists()).toBe(false)
    expect(wrapper.find('[data-kind="other"] button').exists()).toBe(false)
    expect(confirmFn).not.toHaveBeenCalled()
    const firstQuery = fetchTrashMock.mock.calls[0]![0]!
    expect(firstQuery.deleted_after).toBeTruthy()
    expect(firstQuery.deleted_before).toBeTruthy()
    await wrapper.get('button[aria-busy]').trigger('click')
    await flushPromises()
    expect(fetchTrashMock.mock.calls[1]![0]).toEqual({ ...firstQuery, cursor: 'page2' })
    expect(wrapper.findAll('[data-kind]')).toHaveLength(3)
    expect(wrapper.findAll('section h2')).toHaveLength(1)
    await wrapper.get('[data-kind="event"] button').trigger('click')
    await flushPromises()
    expect(confirmFn).toHaveBeenCalledWith(
      expect.objectContaining({ title: expect.stringContaining('会议') }),
    )
    expect(restoreMock).toHaveBeenCalledExactlyOnceWith('event', 13)
    await router.replace('/app/trash?range=all')
    await flushPromises()
    const query = fetchTrashMock.mock.calls.at(-1)![0]!
    expect(query.cursor).toBeUndefined()
    expect(query.deleted_before).toBeUndefined()
    expect(query.deleted_after).toBeUndefined()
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
