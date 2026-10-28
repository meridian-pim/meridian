import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount, flushPromises } from '@vue/test-utils'
import { createI18n } from 'vue-i18n'
import { describe, expect, it } from 'vitest'

import type { EventOccurrenceOut, EventOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { queryKeys } from '@/api/queryKeys'
import { createQueryClient } from '@/lib/query'
import messages from '@/locales/zh-CN'

import EventDetails from '../EventDetails.vue'

function eventOccurrence(overrides: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 1,
    uid: 'uid-1',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21T01:00:00.000Z',
    instance_end: '2026-08-21T02:00:00.000Z',
    summary: 'Selected event',
    status: 'CONFIRMED',
    tags: [],
    etag: '"e1"',
    location: null,
    time_type: 'utc',
    is_all_day: false,
    tzid: 'UTC',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

function taskOccurrence(): TaskOccurrenceOut {
  return {
    id: 7,
    uid: 'task-7',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21',
    instance_end: '2026-08-22',
    summary: 'Related task',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"t7"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-21',
    priority: null,
    percent_complete: 0,
    collection_name: 'Work',
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    undated: false,
  }
}

function eventOut(): EventOut {
  return {
    id: 1,
    href: '/events/1',
    etag: '"e1"',
    uid: 'uid-1',
    collection_id: 1,
    component_type: 'VEVENT',
    summary: 'Selected event',
    description: null,
    location: null,
    status: 'CONFIRMED',
    classification: null,
    categories: [],
    rrule: null,
    time_type: 'utc',
    tzid: 'UTC',
    dtstart: '2026-08-21T01:00:00.000Z',
    dtend: '2026-08-21T02:00:00.000Z',
    tags: [],
    is_recurring: false,
    undated: false,
    reminder_minutes: null,
    alarms: [],
    unsupported_alarm_count: 0,
    priority: null,
    alarm_complexity: 'none',
    raw_data: '',
  }
}

describe('EventDetails 相近日程与待办', () => {
  it('在详情末尾渲染关联项并发出各自的现有打开事件', async () => {
    const occurrence = eventOccurrence()
    const relatedEvent = eventOccurrence({ id: 2, uid: 'uid-2', summary: 'Related event' })
    const relatedTask = taskOccurrence()
    const queryClient = createQueryClient()
    queryClient.setDefaultOptions({ queries: { enabled: false } })
    queryClient.setQueryData(queryKeys.events.detail(occurrence.id), eventOut())
    const i18n = createI18n({
      legacy: false,
      locale: 'zh-CN',
      messages: { 'zh-CN': messages },
    })
    const wrapper = mount(EventDetails, {
      props: {
        occurrence,
        timeZone: 'Asia/Shanghai',
        relatedEvents: [relatedEvent],
        relatedTasks: [relatedTask],
      },
      global: {
        plugins: [i18n, [VueQueryPlugin, { queryClient }]],
        stubs: {
          Badge: true,
          Button: true,
          LinkedText: true,
          OverlayInfoSheet: true,
          ResourceComments: true,
          StartTimerButton: true,
          TrackedTimeSection: true,
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('[data-testid="related-calendar-items"]').exists()).toBe(true)
    await wrapper.get('[data-testid="related-event-2"]').trigger('click')
    await wrapper.get('[data-testid="related-task-task:7"]').trigger('click')
    expect(wrapper.emitted('related-event')?.[0]).toEqual([relatedEvent])
    expect(wrapper.emitted('related-task')?.[0]).toEqual([relatedTask])
    wrapper.unmount()
  })
})
