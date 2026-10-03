import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import { TooltipProvider } from '@/components/ui/tooltip'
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
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

function taskOcc(over: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 3,
    uid: 'task-3',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-23T03:00:00.000Z',
    instance_end: '2026-08-23T04:00:00.000Z',
    summary: 'Write report',
    status: 'CONFIRMED',
    tags: ['focus'],
    etag: '"t1"',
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
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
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
    goal_polarity: null,
    target_ended_at: null,
    reminded_at: null,
    overrun_reminded_at: null,
    created_at: '2026-08-23T01:00:00.000Z',
    updated_at: '2026-08-23T02:00:00.000Z',
    ...over,
  }
}

function mountTimeline(props: Record<string, unknown> = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const dayStarts = (props.dayStarts as number[] | undefined) ?? [
    Date.parse('2026-08-23T00:00:00.000Z'),
  ]
  return mount(
    {
      components: { TimeTimeline, TooltipProvider },
      setup: () => ({
        dayStarts,
        records: [record()],
        events: [eventOcc()],
        tasks: [taskOcc()],
        isToday: false,
        selectedId: null as number | null,
        draft: null as { started_at: string; ended_at: string | null } | null,
        ...props,
      }),
      template: `
        <TooltipProvider :delay-duration="0">
          <TimeTimeline
            :day-starts="dayStarts"
            :records="records"
            :events="events"
            :tasks="tasks"
            :is-today="isToday"
            :selected-id="selectedId"
            :draft="draft"
          />
        </TooltipProvider>
      `,
    },
    {
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    },
  )
}

describe('TimeTimeline', () => {
  it('一列轴：计划和实际重叠时都在，计划不是空灰槽', async () => {
    const wrapper = mountTimeline()
    await flushPromises()
    expect(wrapper.html()).toContain('grid-cols-[3.5rem_1fr]')
    expect(wrapper.html()).not.toContain('grid-cols-[3.5rem_1fr_1fr]')
    expect(wrapper.find('[data-testid="time-axis"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-planned"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis"] button').exists()).toBe(true)
    expect(wrapper.find('.bg-surface-sunken').exists()).toBe(false)
    wrapper.unmount()
  })

  it('选中记录带 inset 描边，进行中带 live 点', async () => {
    const wrapper = mountTimeline({
      records: [record({ id: 7, ended_at: null })],
      selectedId: 7,
    })
    await flushPromises()
    const block = wrapper.find('[data-testid="time-axis"] button')
    expect(block.attributes('style')).toContain('inset 0 0 0 2px')
    expect(block.attributes('style')).toContain('0 0 0 2px var(--color-brand)')
    expect(wrapper.find('[data-testid="time-live"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('编辑草稿在轴上可见', async () => {
    const wrapper = mountTimeline({
      records: [],
      events: [],
      tasks: [],
      draft: {
        started_at: '2026-08-23T05:00:00.000Z',
        ended_at: '2026-08-23T06:00:00.000Z',
      },
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="time-draft"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('周视图渲染 7 列，每列独立排布', async () => {
    const dayStarts = Array.from({ length: 7 }, (_, index) =>
      Date.parse(`2026-08-${String(17 + index).padStart(2, '0')}T00:00:00.000Z`),
    )
    const wrapper = mountTimeline({
      dayStarts,
      records: [
        record({
          id: 1,
          started_at: '2026-08-17T01:00:00.000Z',
          ended_at: '2026-08-17T02:00:00.000Z',
        }),
        record({
          id: 2,
          started_at: '2026-08-19T03:00:00.000Z',
          ended_at: '2026-08-19T04:00:00.000Z',
        }),
      ],
      events: [],
      tasks: [],
    })
    await flushPromises()
    expect(wrapper.html()).toContain('grid-cols-[3.5rem_repeat(7,minmax(0,1fr))]')
    expect(wrapper.find('[data-testid="time-column-header-0"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-column-header-6"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-testid^="time-axis-"]').length).toBe(7)
    expect(wrapper.find('[data-testid="time-axis-0"] button').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis-2"] button').exists()).toBe(true)
    wrapper.unmount()
  })

  it('跨天记录只在重叠的列里出现', async () => {
    const dayStarts = [
      Date.parse('2026-08-23T00:00:00.000Z'),
      Date.parse('2026-08-24T00:00:00.000Z'),
    ]
    const wrapper = mountTimeline({
      dayStarts,
      records: [
        record({
          id: 11,
          started_at: '2026-08-23T22:00:00.000Z',
          ended_at: '2026-08-24T02:00:00.000Z',
        }),
      ],
      events: [],
      tasks: [],
    })
    await flushPromises()
    expect(wrapper.find('[data-testid="time-axis-0"] button').exists()).toBe(true)
    expect(wrapper.find('[data-testid="time-axis-1"] button').exists()).toBe(true)
    wrapper.unmount()
  })
})
