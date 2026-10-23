import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { TaskOut } from '@/api/tasks'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import {
  buildTaskPatch,
  patchHasWritableFields,
  sameTags,
  type TaskPatchDraft,
} from '@/components/tasks/patch'
import { createQueryClient } from '@/lib/query'

function draft(overrides: Partial<TaskPatchDraft> = {}): TaskPatchDraft {
  return {
    summary: 'Rename me',
    originalSummary: 'Old title',
    description: '',
    originalDescription: null,
    dtstart: null,
    originalDtstart: null,
    originalDtstartRaw: null,
    due: '2026-08-19',
    originalDue: '2026-08-19',
    originalDueRaw: '2026-08-19',
    allDay: true,
    originalAllDay: true,
    tzid: 'Asia/Shanghai',
    originalTzid: null,
    timeType: 'date',
    priority: 5,
    originalPriority: 5,
    percentComplete: 0,
    originalPercentComplete: 0,
    tags: ['study'],
    originalTags: ['study'],
    calendarId: 1,
    originalCalendarId: 1,
    rrule: null,
    originalRrule: null,
    reminderDirty: false,
    reminderMinutes: 15,
    alarms: [],
    alarmComplexity: 'simple',
    scope: 'all',
    recurrenceId: null,
    ...overrides,
  }
}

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
    categories: ['study'],
    rrule: null,
    time_type: 'date',
    tzid: null,
    dtstart: null,
    dtend: null,
    tags: ['study'],
    is_recurring: false,
    undated: false,
    due: '2026-08-19',
    percent_complete: 0,
    completed: null,
    priority: 5,
    reminder_minutes: 15,
    alarms: [],
    unsupported_alarm_count: 0,
    alarm_complexity: 'simple',
    raw_data: 'BEGIN:VTODO',
    ...overrides,
  }
}

const formStubs = {
  CollectionPicker: true,
  RecurrenceEditor: true,
  TimezonePicker: true,
}

describe('buildTaskPatch reminder_minutes', () => {
describe('buildTaskPatch dates', () => {
  it('清空截止日期时不发送后端拒绝的 null time_type', () => {
    const body = buildTaskPatch(draft({ due: null, originalDue: '2026-08-19' }))
    expect(body.due).toBeNull()
    expect(body).not.toHaveProperty('time_type')
  })

  it('改 timed due 时发送 zoned time_type、due 和 tzid', () => {
    const body = buildTaskPatch(
      draft({
        allDay: false,
        originalAllDay: true,
        due: '2026-08-22T14:00',
        originalDue: '2026-08-19',
        originalDueRaw: '2026-08-19',
        tzid: 'Asia/Shanghai',
        originalTzid: null,
      }),
    )
    expect(body.time_type).toBe('zoned')
    expect(body.due).toBe('2026-08-22T14:00:00+08:00')
    expect(body.tzid).toBe('Asia/Shanghai')
  })

  it('改 dtstart 时发送 dtstart 和 time_type', () => {
    const body = buildTaskPatch(
      draft({
        dtstart: '2026-08-20',
        originalDtstart: null,
        originalDtstartRaw: null,
      }),
    )
    expect(body.dtstart).toBe('2026-08-20')
    expect(body.time_type).toBe('date')
  })

  it('清空 dtstart 时发送 null', () => {
    const body = buildTaskPatch(
      draft({
        dtstart: null,
        originalDtstart: '2026-08-20',
        originalDtstartRaw: '2026-08-20',
      }),
    )
    expect(body.dtstart).toBeNull()
  })

  it('切换为 timed 时发送 zoned time_type 和 tzid', () => {
    const body = buildTaskPatch(
      draft({
        allDay: false,
        originalAllDay: true,
        due: '2026-08-22T14:00',
        originalDue: '2026-08-19',
        tzid: 'Asia/Shanghai',
      }),
    )
    expect(body.time_type).toBe('zoned')
    expect(body.tzid).toBe('Asia/Shanghai')
  })
})

  it('没动过提醒控件时 PATCH 不含 alarms（改标题也不带）', () => {
    const body = buildTaskPatch(draft({ reminderDirty: false, reminderMinutes: 15, alarmComplexity: 'simple' }))
    expect(body.summary).toBe('Rename me')
    expect(body).not.toHaveProperty('alarms')
    expect(patchHasWritableFields(body)).toBe(true)
  })

  it('混合 complex 闹钟时可提交受支持子集，complex 由服务端保留', () => {
    const body = buildTaskPatch(
      draft({
        reminderDirty: true,
        reminderMinutes: null,
        alarmComplexity: 'complex',
      }),
    )
    expect(body.alarms).toEqual([])
  })

  it('用户编辑提醒后提交完整支持子集，含准时提醒', () => {
    const body = buildTaskPatch(
      draft({
        reminderDirty: true,
        reminderMinutes: 0,
        alarms: [{ trigger_type: 'relative', offset_minutes: 0, related: 'START' }],
        alarmComplexity: 'simple',
        summary: 'Old title',
        originalSummary: 'Old title',
      }),
    )
    expect(body.alarms).toEqual([{ trigger_type: 'relative', offset_minutes: 0, related: 'START' }])
  })
})

describe('buildTaskPatch percent_complete', () => {
  it('完成度未变不带 percent_complete', () => {
    const body = buildTaskPatch(draft({ percentComplete: 0, originalPercentComplete: 0 }))
    expect(body).not.toHaveProperty('percent_complete')
  })

  it('完成度 0→50 带 percent_complete', () => {
    const body = buildTaskPatch(draft({ percentComplete: 50, originalPercentComplete: 0 }))
    expect(body.percent_complete).toBe(50)
  })

  it('原始 null 与展示 0 视为未改', () => {
    const body = buildTaskPatch(draft({ percentComplete: 0, originalPercentComplete: null }))
    expect(body).not.toHaveProperty('percent_complete')
  })
})

describe('sameTags', () => {
  it('只改内容、数量不变时不相等', () => {
    expect(sameTags(['study'], ['work'])).toBe(false)
    expect(sameTags(['study'], ['Study'])).toBe(true)
  })
})

describe('TaskEditForm reminder PATCH', () => {
  it('改标题保存时 getDraft 的 reminderDirty 为 false，组装后不含 reminder_minutes', async () => {
    setActivePinia(createPinia())
    const wrapper = mount(TaskEditForm, {
      props: {
        task: sampleTask(),
        occurrence: null,
        writable: true,
        submitting: false,
      },
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: { ...formStubs, TagInput: true },
      },
    })
    await nextTick()
    await wrapper.get('#task-title').setValue('Renamed')
    const exposed = wrapper.vm as unknown as { getDraft: () => Omit<TaskPatchDraft, 'scope'> }
    const body = buildTaskPatch({ ...exposed.getDraft(), scope: 'all' })
    expect(body.summary).toBe('Renamed')
    expect(exposed.getDraft().reminderDirty).toBe(false)
    expect(body).not.toHaveProperty('reminder_minutes')
    wrapper.unmount()
  })

  it('标签数量不变只改内容时 isDirty', async () => {
    setActivePinia(createPinia())
    const wrapper = mount(TaskEditForm, {
      props: {
        task: sampleTask({ reminder_minutes: null, priority: null, tags: ['study'] }),
        occurrence: null,
        writable: true,
        submitting: false,
      },
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: {
          ...formStubs,
          TagInput: {
            props: ['modelValue'],
            emits: ['update:modelValue'],
            template:
              '<button type="button" class="swap-tag" @click="$emit(\'update:modelValue\', [\'work\'])" />',
          },
        },
      },
    })
    await nextTick()
    const exposed = wrapper.vm as unknown as { isDirty: () => boolean }
    expect(exposed.isDirty()).toBe(false)
    await wrapper.get('.swap-tag').trigger('click')
    expect(exposed.isDirty()).toBe(true)
    wrapper.unmount()
  })
})
