import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { fetchHistory, fetchHistoryVersion } from '@/api/history'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/history', () => ({
  fetchHistory: vi.fn(),
  fetchHistoryVersion: vi.fn(),
  restoreHistoryVersion: vi.fn(),
}))

const fetchHistoryMock = vi.mocked(fetchHistory)
const fetchVersionMock = vi.mocked(fetchHistoryVersion)

const OLD = `BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:old title
END:VEVENT
END:VCALENDAR`

const NEW = `BEGIN:VCALENDAR
BEGIN:VEVENT
SUMMARY:111
END:VEVENT
END:VCALENDAR`

function versionRow(version: number, raw: string, createdAt: string) {
  return {
    version,
    change_type: version === 1 ? ('create' as const) : ('update' as const),
    source: 'rest' as const,
    actor_type: 'user' as const,
    actor_id: 1,
    client_info: null,
    etag: `"v${version}"`,
    restored_from: null,
    created_at: createdAt,
    raw_data: raw,
  }
}

describe('HistoryDrawer', () => {
  beforeEach(() => {
    fetchHistoryMock.mockReset()
    fetchVersionMock.mockReset()
    fetchHistoryMock.mockResolvedValue({
      items: [
        versionRow(1, OLD, '2026-08-21T05:40:00.000Z'),
        versionRow(2, NEW, '2026-08-21T05:41:00.000Z'),
      ],
      next_cursor: null,
    })
    fetchVersionMock.mockImplementation(async (_kind, _id, version) => ({
      ...versionRow(version, version === 1 ? OLD : NEW, '2026-08-21T05:41:00.000Z'),
      parsed: {
        uid: 'evt@test',
        component_type: 'VEVENT',
        summary: version === 1 ? 'old title' : '111',
        categories: [],
      },
      diff: version === 1 ? [] : [{ path: 'SUMMARY', old: 'old title', new: '111' }],
    }))
  })

  it('用居中对话框打开，默认选最新版并显示字段对比', async () => {
    const wrapper = mount(HistoryDrawer, {
      props: { open: true, kind: 'event', resourceId: 7 },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { teleport: false },
      },
      attachTo: document.body,
    })
    await flushPromises()
    await nextTick()

    const dialog = document.querySelector('[data-testid="history-dialog"]')
    expect(dialog).toBeTruthy()
    expect(dialog?.textContent).toContain('历史版本')
    expect(dialog?.textContent).toContain('版本 2')
    expect(dialog?.textContent).toContain('SUMMARY')
    expect(dialog?.textContent).toContain('old title')
    expect(dialog?.textContent).toContain('111')
    expect(dialog?.textContent).not.toContain('没有可对比的上一版')

    const versionButtons = [...document.querySelectorAll('button')].filter((btn) =>
      btn.textContent?.includes('版本 1'),
    )
    expect(versionButtons[0]).toBeTruthy()
    versionButtons[0]!.click()
    await flushPromises()
    await nextTick()
    expect(document.querySelector('[data-testid="history-dialog"]')?.textContent).toContain(
      '没有可对比的上一版',
    )
    wrapper.unmount()
  })
})
