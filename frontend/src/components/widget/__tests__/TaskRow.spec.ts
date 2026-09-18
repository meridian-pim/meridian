import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import TaskRow from '@/components/widget/TaskRow.vue'
import type { WidgetOccurrence } from '@/components/widget/types'

function task(overrides: Partial<WidgetOccurrence> = {}): WidgetOccurrence {
  return {
    id: 9,
    uid: null,
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-17T16:00:00Z',
    instance_end: '2026-08-17T16:00:00Z',
    summary: 'Backup SSD',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: 'Asia/Shanghai',
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-17T16:00:00Z',
    priority: null,
    percent_complete: 0,
    collection_name: null,
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...overrides,
  }
}

describe('TaskRow', () => {
  it('可写时勾选是按钮，只读时是纯展示', async () => {
    const writable = mount(TaskRow, {
      props: { item: task(), today: '2026-08-17', tzid: 'Asia/Shanghai', writable: true },
    })
    const button = writable.get('button')
    expect(button.attributes('aria-pressed')).toBe('false')
    await button.trigger('click')
    expect(writable.emitted('toggle')).toHaveLength(1)
    writable.unmount()

    const readonly = mount(TaskRow, {
      props: { item: task(), today: '2026-08-17', tzid: 'Asia/Shanghai', writable: false },
    })
    expect(readonly.find('button').exists()).toBe(false)
    expect(readonly.text()).toContain('□')
    expect(readonly.text()).toContain('Backup SSD')
    readonly.unmount()
  })

  it('覆盖隐藏降透明度，不用删除线', () => {
    const wrapper = mount(TaskRow, {
      props: {
        item: task({ overlay_hidden: true, overlay: 'hide' }),
        today: '2026-08-17',
        tzid: 'Asia/Shanghai',
        writable: true,
      },
    })
    expect(wrapper.classes().join(' ')).toContain('opacity-30')
    expect(wrapper.html()).not.toContain('line-through')
    expect(wrapper.find('button').exists()).toBe(true)
    wrapper.unmount()
  })
})
