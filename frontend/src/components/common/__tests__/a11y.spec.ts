import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import EventEditorFields from '@/components/calendar/EventEditorFields.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import { Spinner } from '@/components/ui/spinner'
import { TooltipProvider } from '@/components/ui/tooltip'
import TaskRow from '@/components/tasks/TaskRow.vue'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { createQueryClient } from '@/lib/query'

const draft = (): EventEditorDraft => ({
  summary: '',
  allDay: false,
  start: '',
  end: '',
  tzid: 'Asia/Shanghai',
  calendarId: null,
  rrule: null,
  reminderMinutes: null,
  alarms: [],
  location: '',
  tags: [],
  description: '',
  status: 'CONFIRMED',
  priority: null,
})

function sampleTask(): TaskOccurrenceOut {
  return {
    id: 4,
    uid: 't1',
    collection_id: 2,
    recurrence_id: null,
    instance_start: '2026-08-19T00:00:00+00:00',
    instance_end: '2026-08-20T00:00:00+00:00',
    summary: 'Write homework',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"e"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-19T00:00:00+00:00',
    priority: null,
    percent_complete: 0,
    collection_name: 'Cal',
    collection_color: null,
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
  }
}

describe('accessible names', () => {
  it('Spinner 用「加载中」而不是英文 Loading', () => {
    const wrapper = mount(Spinner)
    expect(wrapper.attributes('aria-label')).toBe('加载中')
  })

  it('待办行的打开按钮名字是标题，不是泛化的「打开待办」', () => {
    const wrapper = mount(
      {
        components: { TaskRow, TooltipProvider },
        setup: () => ({ item: sampleTask() }),
        template: '<TooltipProvider><TaskRow :item="item" :source-readonly="false" :can-overlay-edit="true" /></TooltipProvider>',
      },
      {
        global: {
          plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        },
      },
    )
    const open = wrapper.findAll('button').find((btn) => btn.text().includes('Write homework'))
    expect(open).toBeTruthy()
    expect(open!.attributes('aria-label')).toBeUndefined()
    expect(open!.text()).toContain('Write homework')
  })

  it('事件表单的可见标签绑到控件，错误有 alert', async () => {
    const wrapper = mount(EventEditorFields, {
      props: {
        form: draft(),
        fieldErrors: { summary: '请填写标题' },
        alarmComplexity: 'none',
        collections: [],
      },
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: {
          MarkdownEditor: { template: '<textarea />' },
        },
      },
    })
    await nextTick()
    const summary = wrapper.find('input').element as HTMLInputElement
    expect(summary.id.length).toBeGreaterThan(0)
    const label = wrapper.findAll('label').find((node) => node.attributes('for') === summary.id)
    expect(label?.text()).toContain('添加标题')
    expect(summary.getAttribute('aria-invalid')).toBe('true')
    const alert = wrapper.find('[role="alert"]')
    expect(alert.text()).toBe('请填写标题')
    expect(summary.getAttribute('aria-describedby')).toBe(alert.attributes('id'))
  })
})
