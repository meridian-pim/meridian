import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { TaskOut } from '@/api/tasks'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import type { TaskPatchDraft } from '@/components/tasks/patch'
import { Switch } from '@/components/ui/switch'
import { createQueryClient } from '@/lib/query'

function sampleTask(overrides: Partial<TaskOut> = {}): TaskOut {
  return {
    id: 4,
    href: '/tasks/4',
    etag: '"e"',
    uid: 'uid-4',
    collection_id: 1,
    component_type: 'VTODO',
    summary: 'Old title',
    description: null,
    location: null,
    status: 'NEEDS-ACTION',
    classification: null,
    categories: [],
    rrule: null,
    time_type: 'date',
    tzid: null,
    dtstart: null,
    dtend: null,
    tags: [],
    is_recurring: false,
    undated: false,
    due: '2026-08-19',
    percent_complete: 0,
    completed: null,
    priority: null,
    reminder_minutes: null,
    alarms: [],
    unsupported_alarm_count: 0,
    alarm_complexity: 'none',
    raw_data: 'BEGIN:VTODO',
    ...overrides,
  }
}

const stubs = {
  CollectionPicker: true,
  RecurrenceEditor: true,
  TagInput: true,
  TimezonePicker: true,
  AlarmManager: true,
  MarkdownEditor: {
    props: ['modelValue', 'placeholder', 'disabled', 'searchMentions'],
    emits: ['update:modelValue'],
    template:
      '<textarea :value="modelValue" :placeholder="placeholder" :disabled="disabled" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
}

function mountForm(props: Record<string, unknown> = {}) {
  setActivePinia(createPinia())
  return mount(TaskEditForm, {
    props: {
      task: sampleTask(),
      occurrence: null,
      writable: true,
      submitting: false,
      ...props,
    },
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs,
    },
  })
}

describe('TaskEditForm more + recurrenceId', () => {
  it('无高级字段时「更多选项」默认展开', async () => {
    const wrapper = mountForm({ defaultCalendarId: 1 })
    await nextTick()
    expect(wrapper.get('[data-testid="task-more"]').attributes('data-state')).toBe('open')
    expect(wrapper.get('[data-testid="task-more"]').text()).toContain('更多选项')
    wrapper.unmount()
  })

  it('已有标签时「更多选项」默认展开', async () => {
    const wrapper = mountForm({ task: sampleTask({ tags: ['work'] }) })
    await nextTick()
    expect(wrapper.get('[data-testid="task-more"]').attributes('data-state')).toBe('open')
    wrapper.unmount()
  })

  it('occurrence 为空时 draft.recurrenceId 回退到 prop', async () => {
    const wrapper = mountForm({ recurrenceId: '20260821T140000' })
    await nextTick()
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    expect(exposed.getDraft().recurrenceId).toBe('20260821T140000')
    wrapper.unmount()
  })

  it('datetime 任务保留原始 time_type 和 due ISO', async () => {
    const wrapper = mountForm({
      task: sampleTask({
        time_type: 'zoned',
        tzid: 'Asia/Shanghai',
        due: '2026-08-21T14:00:00+08:00',
      }),
    })
    await nextTick()
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    const draft = exposed.getDraft()
    expect(draft.timeType).toBe('zoned')
    expect(draft.originalDueRaw).toBe('2026-08-21T14:00:00+08:00')
    expect(draft.allDay).toBe(false)
    expect(draft.due).toBe('2026-08-21T14:00')
    wrapper.unmount()
  })

  it('冲突稿含标签优先级和重复，填回后进 draft', async () => {
    const wrapper = mountForm({
      yourChanges: {
        summary: 'Stashed',
        originalSummary: 'Old title',
        description: 'notes',
        originalDescription: null,
        dtstart: '2026-08-21',
        originalDtstart: null,
        originalDtstartRaw: null,
        due: '2026-08-22',
        originalDue: '2026-08-19',
        originalDueRaw: '2026-08-19',
        allDay: true,
        originalAllDay: true,
        tzid: 'UTC',
        originalTzid: null,
        timeType: 'date',
        priority: 1,
        originalPriority: null,
        percentComplete: 40,
        originalPercentComplete: 0,
        tags: ['work'],
        originalTags: [],
        calendarId: 2,
        originalCalendarId: 1,
        rrule: 'FREQ=WEEKLY',
        originalRrule: null,
        reminderDirty: true,
        reminderMinutes: 15,
        alarmComplexity: 'none',
        recurrenceId: null,
      },
    })
    await nextTick()
    expect(wrapper.get('[data-testid="task-conflict-stash"]').text()).toContain('work')
    expect(wrapper.get('[data-testid="task-conflict-stash"]').text()).toContain('FREQ=WEEKLY')
    await wrapper.get('[data-testid="restore-conflict"]').trigger('click')
    await nextTick()
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    const draft = exposed.getDraft()
    expect(draft.summary).toBe('Stashed')
    expect(draft.tags).toEqual(['work'])
    expect(draft.priority).toBe(1)
    expect(draft.percentComplete).toBe(40)
    expect(draft.rrule).toBe('FREQ=WEEKLY')
    expect(draft.calendarId).toBe(2)
    wrapper.unmount()
  })

  it('载入完成度 40 进 draft，改输入变脏，100 仍是完成度', async () => {
    const wrapper = mountForm({ task: sampleTask({ percent_complete: 40 }) })
    await nextTick()
    const exposed = wrapper.vm as unknown as {
      getDraft: () => Omit<TaskPatchDraft, 'scope'>
      isDirty: () => boolean
    }
    expect(exposed.getDraft().percentComplete).toBe(40)
    expect(exposed.isDirty()).toBe(false)
    expect(wrapper.get('[data-testid="task-more"]').attributes('data-state')).toBe('open')
    await wrapper.get('#task-percent').setValue(70)
    await nextTick()
    expect(exposed.isDirty()).toBe(true)
    expect(exposed.getDraft().percentComplete).toBe(70)
    wrapper.unmount()

    const done = mountForm({ task: sampleTask({ percent_complete: 100 }) })
    await nextTick()
    const doneExposed = done.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    expect(doneExposed.getDraft().percentComplete).toBe(100)
    done.unmount()
  })
})

describe('TaskEditForm date/time inputs', () => {
  it('新建时默认全天、开始/截止为空', async () => {
    const wrapper = mountForm({ mode: 'create', task: null, defaultCalendarId: 1 })
    await nextTick()
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    const draft = exposed.getDraft()
    expect(draft.allDay).toBe(true)
    expect(draft.dtstart).toBeNull()
    expect(draft.due).toBeNull()
    expect(wrapper.get('[data-testid="task-dtstart"]').attributes('type')).toBe('date')
    expect(wrapper.get('[data-testid="task-due"]').attributes('type')).toBe('date')
    wrapper.unmount()
  })

  it('切换为非全天时显示 datetime-local 和时区选择', async () => {
    const wrapper = mountForm({ mode: 'create', task: null, defaultCalendarId: 1 })
    await nextTick()
    await wrapper.getComponent(Switch).vm.$emit('update:modelValue', false)
    await nextTick()
    expect(wrapper.get('[data-testid="task-dtstart"]').attributes('type')).toBe('datetime-local')
    expect(wrapper.get('[data-testid="task-due"]').attributes('type')).toBe('datetime-local')
    expect(wrapper.find('[data-testid="task-tzid"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('编辑带 dtstart 的任务时载入开始日期', async () => {
    const wrapper = mountForm({
      task: sampleTask({
        dtstart: '2026-08-18',
        due: '2026-08-19',
      }),
    })
    await nextTick()
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    const draft = exposed.getDraft()
    expect(draft.dtstart).toBe('2026-08-18')
    expect(draft.due).toBe('2026-08-19')
    wrapper.unmount()
  })

  it('改截止日期后 isDirty', async () => {
    const wrapper = mountForm()
    await nextTick()
    const exposed = wrapper.vm as unknown as { isDirty: () => boolean }
    expect(exposed.isDirty()).toBe(false)
    await wrapper.get('[data-testid="task-due"]').setValue('2026-08-25')
    await nextTick()
    expect(exposed.isDirty()).toBe(true)
    wrapper.unmount()
  })
})
