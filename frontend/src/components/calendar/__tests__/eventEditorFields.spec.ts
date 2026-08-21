import { nextTick, reactive } from 'vue'
import { mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { describe, expect, it } from 'vitest'

import EventEditorFields from '@/components/calendar/EventEditorFields.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import { Switch } from '@/components/ui/switch'
import { createQueryClient } from '@/lib/query'

function draft(over: Partial<EventEditorDraft> = {}): EventEditorDraft {
  return {
    summary: '',
    allDay: false,
    start: '2026-08-21T14:30',
    end: '2026-08-21T16:00',
    tzid: 'Asia/Shanghai',
    calendarId: null,
    rrule: null,
    reminderMinutes: null,
    location: '',
    tags: [],
    description: '',
    status: 'CONFIRMED',
    ...over,
  }
}

describe('EventEditorFields all-day switch', () => {
  it('rewrites start/end when toggling all-day so the inputs are not blank', async () => {
    const form = reactive(draft())
    const wrapper = mount(EventEditorFields, {
      props: {
        form,
        fieldErrors: {},
        alarmComplexity: 'none',
        collections: [],
      },
      global: {
        plugins: [[VueQueryPlugin, { queryClient: createQueryClient() }]],
      },
    })
    await nextTick()

    await wrapper.getComponent(Switch).vm.$emit('update:modelValue', true)
    await nextTick()
    expect(form.allDay).toBe(true)
    expect(form.start).toBe('2026-08-21')
    expect(form.end).toBe('2026-08-21')

    await wrapper.getComponent(Switch).vm.$emit('update:modelValue', false)
    await nextTick()
    expect(form.allDay).toBe(false)
    expect(form.start).toBe('2026-08-21T14:30')
    expect(form.end).toBe('2026-08-21T16:00')
  })
})
