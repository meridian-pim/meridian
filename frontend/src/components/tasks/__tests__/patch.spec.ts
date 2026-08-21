import { nextTick } from 'vue'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { TaskOut } from '@/api/tasks'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import { buildTaskPatch, patchHasWritableFields, type TaskPatchDraft } from '@/components/tasks/patch'
import { createQueryClient } from '@/lib/query'

function draft(overrides: Partial<TaskPatchDraft> = {}): TaskPatchDraft {
  return {
    summary: 'Rename me',
    originalSummary: 'Old title',
    description: '',
    originalDescription: null,
    due: '2026-08-19',
    originalDue: '2026-08-19',
    priority: 5,
    originalPriority: 5,
    tags: ['study'],
    originalTags: ['study'],
    calendarId: 1,
    originalCalendarId: 1,
    rrule: null,
    originalRrule: null,
    reminderDirty: false,
    reminderMinutes: 15,
    alarmComplexity: 'simple',
    scope: 'all',
    recurrenceId: null,
    ...overrides,
  }
}

describe('buildTaskPatch reminder_minutes', () => {
  it('清空截止日期时不发送后端拒绝的 null time_type', () => {
    const body = buildTaskPatch(draft({ due: null, originalDue: '2026-08-19' }))
    expect(body.due).toBeNull()
    expect(body).not.toHaveProperty('time_type')
  })

  it('没动过提醒控件时 PATCH 不含 reminder_minutes（改标题也不带）', () => {
    const body = buildTaskPatch(draft({ reminderDirty: false, reminderMinutes: 15, alarmComplexity: 'simple' }))
    expect(body.summary).toBe('Rename me')
    expect(body).not.toHaveProperty('reminder_minutes')
    expect(patchHasWritableFields(body)).toBe(true)
  })

  it('complex 闹钟即使 dirty 也不带 reminder_minutes', () => {
    const body = buildTaskPatch(
      draft({
        reminderDirty: true,
        reminderMinutes: null,
        alarmComplexity: 'complex',
      }),
    )
    expect(body).not.toHaveProperty('reminder_minutes')
  })

  it('用户动过 simple 提醒才带 reminder_minutes，0 也要带', () => {
    const body = buildTaskPatch(
      draft({
        reminderDirty: true,
        reminderMinutes: 0,
        alarmComplexity: 'simple',
        summary: 'Old title',
        originalSummary: 'Old title',
      }),
    )
    expect(body.reminder_minutes).toBe(0)
  })
})

describe('TaskEditForm reminder PATCH', () => {
  it('改标题保存时 getDraft 的 reminderDirty 为 false，组装后不含 reminder_minutes', async () => {
    setActivePinia(createPinia())
    const task: TaskOut = {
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
      alarm_complexity: 'simple',
      raw_data: 'BEGIN:VTODO',
    }
    const wrapper = mount(TaskEditForm, {
      props: {
        task,
        occurrence: null,
        writable: true,
        submitting: false,
      },
      global: {
        plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
        stubs: {
          CollectionPicker: true,
          RecurrenceEditor: true,
          TagInput: true,
          NaturalDateInput: true,
        },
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
})
