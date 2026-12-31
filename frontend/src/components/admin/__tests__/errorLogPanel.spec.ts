import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { expect, it, vi } from 'vitest'

import { fetchAdminErrorLogs } from '@/api/admin'
import ErrorLogPanel from '@/components/admin/ErrorLogPanel.vue'
import { createQueryClient } from '@/lib/query'
import { useAuthStore } from '@/stores/auth'

vi.mock('@/api/admin', () => ({ fetchAdminErrorLogs: vi.fn() }))

it('按用户时区查询完整七天并对齐表格页长，清除筛选后取消时间限制', async () => {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().$patch({ user: { default_tzid: 'America/New_York' } })
  vi.setSystemTime(new Date('2026-03-09T02:00:00Z'))
  const fetchLogs = vi
    .mocked(fetchAdminErrorLogs)
    .mockResolvedValue({ items: [], next_cursor: null })
  const wrapper = mount(ErrorLogPanel, {
    global: { plugins: [pinia, [VueQueryPlugin, { queryClient: createQueryClient() }]] },
  })
  try {
    await vi.waitFor(() => expect(fetchLogs).toHaveBeenCalled())
    expect(fetchLogs.mock.calls[0]?.[0]).toEqual({
      limit: 100,
      since: '2026-03-02T05:00:00.000Z',
      until: '2026-03-09T04:00:00.000Z',
    })
    await wrapper
      .findAll('button')
      .find((button) => button.text() === '清除全部筛选')!
      .trigger('click')
    await vi.waitFor(() => expect(fetchLogs.mock.calls.at(-1)?.[0]).toEqual({ limit: 100 }))
  } finally {
    wrapper.unmount()
    vi.useRealTimers()
  }
})
