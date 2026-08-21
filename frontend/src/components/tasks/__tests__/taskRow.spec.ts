import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import type { TaskOccurrenceOut } from '@/api/tasks'
import TaskRow from '@/components/tasks/TaskRow.vue'

function task(overrides: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 1,
    uid: 'u',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-01T00:00:00+00:00',
    instance_end: '2026-08-02T00:00:00+00:00',
    summary: 'A very long overdue title that should truncate',
    status: 'NEEDS-ACTION',
    tags: ['work', 'home'],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: true,
    due: '2026-08-01T00:00:00+00:00',
    priority: 1,
    percent_complete: 0,
    collection_name: 'Cal',
    collection_color: null,
    undated: false,
    ...overrides,
  }
}

describe('TaskRow', () => {
  it('逾期高优先级行有警告色、标签、title 和铃铛名称', () => {
    const item = task()
    const wrapper = mount(TaskRow, {
      props: { item, readonly: false, now: new Date(2026, 7, 19, 12, 0, 0), selected: true },
    })
    expect(wrapper.attributes('aria-current')).toBe('true')
    expect(wrapper.classes().join(' ')).toContain('bg-warning/15')
    expect(wrapper.text()).toContain('高')
    expect(wrapper.text()).toContain('#work')
    expect(wrapper.get('span.truncate').attributes('title')).toBe(item.summary)
    expect(wrapper.get('svg').attributes('aria-label') || wrapper.html()).toContain('提醒')
    wrapper.unmount()
  })
})
