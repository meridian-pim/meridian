import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import EventRow from '@/components/widget/EventRow.vue'
import type { WidgetOccurrence } from '@/components/widget/types'

function event(overrides: Partial<WidgetOccurrence> = {}): WidgetOccurrence {
  return {
    id: 3,
    uid: null,
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-17T05:30:00Z',
    instance_end: '2026-08-17T06:30:00Z',
    summary: 'Math',
    status: 'CONFIRMED',
    tags: [],
    etag: '"e"',
    location: null,
    time_type: 'date-time',
    is_all_day: false,
    tzid: 'Asia/Shanghai',
    is_recurring: false,
    has_alarms: false,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: null,
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

describe('EventRow', () => {
  it('标题是 text-sm，有时间，past 会淡', () => {
    const wrapper = mount(EventRow, {
      props: {
        item: event(),
        tzid: 'Asia/Shanghai',
        next: false,
        current: false,
        past: true,
      },
    })
    expect(wrapper.classes()).toContain('text-sm')
    expect(wrapper.text()).toContain('Math')
    expect(wrapper.text()).toMatch(/\d{2}:\d{2}/)
    expect(wrapper.classes()).toContain('opacity-60')
    wrapper.unmount()
  })
})
