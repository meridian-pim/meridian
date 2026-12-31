import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchAdminCrashReport, fetchAdminCrashReports, type CrashReport } from '@/api/admin'
import CrashReportPanel from '@/components/admin/CrashReportPanel.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/admin', () => ({
  fetchAdminCrashReports: vi.fn(),
  fetchAdminCrashReport: vi.fn(),
}))

function panel() {
  return mount(CrashReportPanel, {
    attachTo: document.body,
    global: {
      plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { teleport: false, RouterLink: true },
    },
  })
}

describe('CrashReportPanel', () => {
  beforeEach(() => {
    vi.resetAllMocks()
  })

  it.each([true, false])('区分没有记录和无法记录，available=%s', async (available) => {
    vi.mocked(fetchAdminCrashReports).mockResolvedValue({ available, items: [] })
    const wrapper = panel()
    try {
      await vi.waitFor(() => {
        expect(wrapper.text()).toContain(available ? '还没有崩溃记录' : '当前无法记录服务崩溃')
      })
      expect(wrapper.text()).toContain('崩溃记录保存在服务器上，最多保留 50 条')
      expect(fetchAdminCrashReport).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
    }
  })

  it.each(['startup', 'runtime', 'unknown'] as const)('按需打开详情 %s', async (kind) => {
    const summary = {
      id: 'a28e8db0-5c1b-45c7-8c14-4c1d2cbb40a0',
      version: '1.0.0',
      kind,
      recorded_at: '2026-09-12T08:01:00Z',
      last_confirmed_at: '2026-09-12T08:00:00Z',
      exception_type: kind === 'unknown' ? null : 'RuntimeError',
    }
    const report: CrashReport = {
      ...summary,
      stack: kind === 'runtime' ? ['meridian.main:12'] : [],
    }
    vi.mocked(fetchAdminCrashReports).mockResolvedValue({ available: true, items: [summary] })
    vi.mocked(fetchAdminCrashReport).mockResolvedValue(report)
    const wrapper = panel()
    try {
      await vi.waitFor(() => expect(wrapper.find('li button').exists()).toBe(true))
      expect(wrapper.text()).toContain('崩溃记录保存在服务器上，最多保留 50 条')
      expect(fetchAdminCrashReport).not.toHaveBeenCalled()
      await wrapper.get('li button').trigger('click')
      await vi.waitFor(() => {
        expect(fetchAdminCrashReport).toHaveBeenCalledWith(summary.id, expect.anything())
        const text = document.querySelector('[role="dialog"]')?.textContent
        if (kind === 'unknown') {
          expect(text).toContain('最后确认运行')
          expect(text).toContain('发现时间')
          expect(text).toContain('没有可用堆栈')
          expect(text).not.toContain('发生时间')
        } else {
          expect(text).toContain('RuntimeError')
          expect(text).toContain(kind === 'runtime' ? 'meridian.main:12' : '没有可显示的堆栈')
        }
      })
    } finally {
      wrapper.unmount()
    }
  })
})
