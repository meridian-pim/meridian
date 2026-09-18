import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import DateRow from '@/components/widget/DateRow.vue'
import type { WidgetOccurrence } from '@/components/widget/types'

describe('DateRow', () => {
  it('标题是 text-sm', () => {
    const wrapper = mount(DateRow, {
      props: {
        item: {
          id: 4,
          uid: null,
          collection_id: 1,
          recurrence_id: null,
          instance_start: '2026-08-18T00:00:00Z',
          instance_end: '2026-08-18T00:00:00Z',
          summary: 'Alice',
          status: null,
          tags: [],
          etag: null,
          location: null,
          time_type: 'date',
          is_all_day: true,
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
        } satisfies WidgetOccurrence,
        today: '2026-08-17',
        tzid: 'Asia/Shanghai',
      },
    })
    expect(wrapper.classes()).toContain('text-sm')
    expect(wrapper.text()).toContain('Alice')
    wrapper.unmount()
  })
})
