import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut } from '@/api/events'
import type { TimeRecordOut } from '@/api/time'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import { createQueryClient } from '@/lib/query'

function eventOcc(over: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 9,
    uid: 'evt-9',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-23T01:00:00.000Z',
    instance_end: '2026-08-23T02:00:00.000Z',
    summary: 'Standup',
    status: 'CONFIRMED',
    tags: ['work'],
    etag: '"e1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'UTC',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: '#336699',
    ...over,
  }
}

function record(over: Partial<TimeRecordOut> = {}): TimeRecordOut {
  return {
    id: 1,
    description: 'Standup #work',
    started_at: '2026-08-23T01:00:00.000Z',
    ended_at: '2026-08-23T02:00:00.000Z',
    linked_resource_id: 9,
    linked_component_type: 'VEVENT',
    linked_summary: 'Standup',
    planned_end_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    created_at: '2026-08-23T01:00:00.000Z',
    updated_at: '2026-08-23T02:00:00.000Z',
    ...over,
  }
}

describe('TimeTimeline', () => {
  it('一列轴：计划和实际重叠时都在，计划不是空灰槽', async () => {
    const wrapper = mount(TimeTimeline, {
      props: {
        dayStartMs: Date.parse('2026-08-23T00:00:00.000Z'),
        records: [record()],
        events: [eventOcc()],
        tasks: [],
        isToday: false,
      },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await flushPromises()
    expect(wrapper.html()).toContain('grid-cols-[3.5rem_1fr]')
    expect(wrapper.html()).not.toContain('grid-cols-[3.5rem_1fr_1fr]')
    expect(wrapper.find('[data-testid="time-axis"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-planned"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis"] button').exists()).toBe(true)
    expect(wrapper.find('.bg-surface-sunken').exists()).toBe(false)
    wrapper.unmount()
  })
})
