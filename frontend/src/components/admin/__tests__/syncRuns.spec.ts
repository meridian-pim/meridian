import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchAdminSyncRuns, type AdminSyncRunOut } from '@/api/admin'
import SyncRunsPanel from '@/components/admin/SyncRunsPanel.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/admin', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/admin')>()
  return {
    ...actual,
    fetchAdminSyncRuns: vi.fn(),
  }
})

const fetchRuns = vi.mocked(fetchAdminSyncRuns)

function run(over: Partial<AdminSyncRunOut> = {}): AdminSyncRunOut {
  return {
    id: 11,
    source_id: 3,
    started_at: '2026-08-19T01:00:00.000Z',
    finished_at: '2026-08-19T01:00:02.000Z',
    outcome: 'success',
    created_count: 4,
    updated_count: 1,
    deleted_count: 2,
    error: null,
    ...over,
  }
}

describe('SyncRunsPanel', { timeout: 15_000 }, () => {
  beforeEach(() => {
    fetchRuns.mockReset()
  })

  it('渲染历次新增/更新/删除与结果，并支持加载更多', async () => {
    fetchRuns.mockImplementation(async (query) => {
      if (!query?.cursor) {
        return { items: [run({ id: 11 })], next_cursor: 'c2' }
      }
      return {
        items: [run({ id: 12, outcome: 'failure', created_count: 0, error: 'timeout' })],
        next_cursor: null,
      }
    })
    const queryClient = createQueryClient()
    const wrapper = mount(SyncRunsPanel, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('同步历史')
      expect(wrapper.text()).toContain('成功')
      expect(wrapper.text()).toContain('4')
      expect(wrapper.text()).toContain('1')
      expect(wrapper.text()).toContain('2')
    })
    expect(wrapper.text()).not.toContain('timeout')
    const loadMore = wrapper.findAll('button').find((btn) => btn.text().includes('加载更多'))
    expect(loadMore).toBeTruthy()
    await loadMore?.trigger('click')
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('timeout')
      expect(wrapper.text()).toContain('失败')
    })
    wrapper.unmount()
  })

  it('选中源时带 source_id 查询', async () => {
    fetchRuns.mockResolvedValue({ items: [run()], next_cursor: null })
    const queryClient = createQueryClient()
    const wrapper = mount(SyncRunsPanel, {
      props: { sourceId: 3, sourceName: 'Work' },
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
      },
    })
    await vi.waitFor(() => {
      expect(wrapper.text()).toContain('Work')
      expect(fetchRuns).toHaveBeenCalled()
    })
    const query = fetchRuns.mock.calls[0]?.[0]
    expect(query?.source_id).toBe(3)
    wrapper.unmount()
  })
})
