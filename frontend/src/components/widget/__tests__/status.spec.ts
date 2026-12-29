import { describe, expect, it } from 'vitest'

import { displayTitleWithTags, isTaskCompleted, isTaskOverdue } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

function occ(overrides: Partial<WidgetOccurrence>): WidgetOccurrence {
  return {
    id: 1,
    uid: null,
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-16T16:00:00Z',
    instance_end: '2026-08-16T16:00:00Z',
    summary: 'Task',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: null,
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: 'Asia/Shanghai',
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-16T16:00:00Z',
    priority: null,
    percent_complete: 0,
    collection_name: null,
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

describe('widget task status', () => {
  it('COMPLETED 或 100% 视为完成', () => {
    expect(isTaskCompleted(occ({ status: 'COMPLETED' }))).toBe(true)
    expect(isTaskCompleted(occ({ status: 'NEEDS-ACTION', percent_complete: 100 }))).toBe(true)
    expect(isTaskCompleted(occ({ status: 'NEEDS-ACTION', percent_complete: 0 }))).toBe(false)
  })

  it('用户时区里纯日期过完当天才逾期', () => {
    expect(
      isTaskOverdue(
        occ({ due: '2026-08-15T16:00:00Z' }),
        new Date('2026-08-17T04:00:00Z'),
        'Asia/Shanghai',
      ),
    ).toBe(true)
    expect(isTaskOverdue(occ({}), new Date('2026-08-17T04:00:00Z'), 'Asia/Shanghai')).toBe(false)
    expect(
      isTaskOverdue(
        occ({ due: '2026-08-17T16:00:00Z' }),
        new Date('2026-08-17T04:00:00Z'),
        'Asia/Shanghai',
      ),
    ).toBe(false)
  })

  it('把 CATEGORIES 补回标题里的 #tag', () => {
    expect(displayTitleWithTags('standup', ['ops'])).toBe('standup #ops')
    expect(displayTitleWithTags('standup #ops', ['ops'])).toBe('standup #ops')
  })
})
