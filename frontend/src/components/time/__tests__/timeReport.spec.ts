import { createPinia } from 'pinia'
import { nextTick } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it, vi } from 'vitest'

import { fetchTimeRecords, fetchTimeRecordSummary, type TimeRecordOut } from '@/api/time'
import TimeReport from '@/components/time/TimeReport.vue'
import { createQueryClient } from '@/lib/query'

vi.mock('@/api/time', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/time')>()
  return {
    ...actual,
    fetchTimeRecords: vi.fn(),
    fetchTimeRecordSummary: vi.fn(),
  }
})

const fetchRecords = vi.mocked(fetchTimeRecords)
const fetchSummary = vi.mocked(fetchTimeRecordSummary)

function record(over: Partial<TimeRecordOut> = {}): TimeRecordOut {
  return {
    id: 1,
    description: 'Read #study',
    started_at: '2026-08-23T01:00:00+00:00',
    ended_at: '2026-08-23T02:00:00+00:00',
    linked_resource_id: 9,
    linked_component_type: 'VEVENT',
    linked_summary: 'Standup',
    planned_end_at: null,
    goal_polarity: null,
    target_ended_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    created_at: '2026-08-23T01:00:00+00:00',
    updated_at: '2026-08-23T02:00:00+00:00',
    ...over,
  }
}

describe('TimeReport search', () => {
  it('按描述 / 关联标题 / #标签过滤当前已加载记录', async () => {
    fetchRecords.mockResolvedValue([
      record({ id: 1, description: 'Read #study', linked_summary: 'Book' }),
      record({ id: 2, description: 'Walk', linked_summary: 'Park' }),
    ])
    fetchSummary.mockResolvedValue({
      start: '2026-08-23T00:00:00+00:00',
      end: '2026-08-24T00:00:00+00:00',
      total_seconds: 3600,
      running_count: 0,
      by_tag: [
        { name: 'study', seconds: 3600 },
        { name: 'health', seconds: 600 },
      ],
      by_link: [
        { resource_id: 9, summary: 'Book', component_type: 'VEVENT', seconds: 3600 },
        { resource_id: 8, summary: 'Park', component_type: 'VEVENT', seconds: 600 },
      ],
    })
    const wrapper = mount(TimeReport, {
      props: {
        start: '2026-08-23T00:00:00+00:00',
        end: '2026-08-24T00:00:00+00:00',
        events: [],
      },
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await flushPromises()
    expect(wrapper.text()).toContain('Read #study')
    expect(wrapper.text()).toContain('Walk')

    await wrapper.get('input[type=search]').setValue('study')
    await nextTick()
    expect(wrapper.text()).toContain('Read #study')
    expect(wrapper.text()).not.toContain('Walk')
    expect(wrapper.text()).toContain('#study')
    expect(wrapper.text()).not.toContain('#health')

    await wrapper.get('input[type=search]').setValue('Park')
    await nextTick()
    expect(wrapper.text()).toContain('Walk')
    expect(wrapper.text()).not.toContain('Read #study')
    expect(wrapper.text()).toContain('Park')
    expect(wrapper.text()).not.toContain('Book')
    wrapper.unmount()
  })
})
