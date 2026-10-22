import { defineComponent, h, nextTick, reactive } from 'vue'
import { mount, type Stubs } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import type { Collection } from '@/api/collections'
import EventEditorFields from '@/components/calendar/EventEditorFields.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import { Switch } from '@/components/ui/switch'
import { searchMarkdownMentions } from '@/lib/markdown/searchMentions'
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
    alarms: [],
    location: '',
    tags: [],
    description: '',
    status: 'CONFIRMED',
    priority: null,
    ...over,
  }
}

const MarkdownEditorStub = defineComponent({
  name: 'MarkdownEditor',
  props: {
    modelValue: { type: String, default: '' },
    searchMentions: { type: Function, default: undefined },
  },
  emits: ['update:modelValue'],
  setup(props, { emit }) {
    return () =>
      h('textarea', {
        value: props.modelValue,
        onInput: (event: Event) => {
          emit('update:modelValue', (event.target as HTMLTextAreaElement).value)
        },
      })
  },
})

function calendar(over: Partial<Collection> = {}): Collection {
  return {
    id: 7,
    type: 'calendar',
    slug: 'work',
    name: 'Work',
    description: null,
    color: null,
    display_order: 0,
    source_type: 'local',
    supported_components: ['VEVENT'],
    calendar_timezone: 'America/New_York',
    writable: true,
    etag: '"c7"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/work/',
    compat_url: '/caldav/u/work/',
    resource_count: 0,
    ...over,
  }
}

function mountFields(
  form: EventEditorDraft,
  extra: {
    conflictDraft?: EventEditorDraft | null
    collections?: Collection[]
    stubs?: Stubs
    lockTimes?: boolean
    lockedTimeLabel?: string
  } = {},
) {
  return mount(EventEditorFields, {
    props: {
      form,
      fieldErrors: {},
      alarmComplexity: 'none',
      collections: extra.collections ?? [],
      conflictDraft: extra.conflictDraft ?? null,
      lockTimes: extra.lockTimes,
      lockedTimeLabel: extra.lockedTimeLabel,
    },
    global: {
      plugins: [createPinia(), [VueQueryPlugin, { queryClient: createQueryClient() }]],
      stubs: { MarkdownEditor: MarkdownEditorStub, ...extra.stubs },
    },
  })
}

describe('EventEditorFields all-day switch', () => {
  it('rewrites start/end when toggling all-day so the inputs are not blank', async () => {
    const form = reactive(draft())
    const wrapper = mountFields(form)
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
    wrapper.unmount()
  })
})

describe('EventEditorFields timezone change', () => {
  it('rewrites start/end wall clocks when the tzid changes', async () => {
    const form = reactive(
      draft({
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        tzid: 'America/New_York',
      }),
    )
    const TimezoneStub = defineComponent({
      name: 'TimezonePicker',
      props: { modelValue: { type: String, default: '' } },
      emits: ['update:modelValue'],
      setup(props, { emit }) {
        return () =>
          h(
            'button',
            {
              type: 'button',
              'data-testid': 'tzid-picker',
              onClick: () => emit('update:modelValue', 'Asia/Shanghai'),
            },
            props.modelValue,
          )
      },
    })
    const wrapper = mountFields(form, { stubs: { TimezonePicker: TimezoneStub } })
    await nextTick()

    await wrapper.get('[data-testid="tzid-picker"]').trigger('click')
    await nextTick()
    expect(form.tzid).toBe('Asia/Shanghai')
    expect(form.start).toBe('2026-08-21T21:00')
    expect(form.end).toBe('2026-08-21T22:00')
    wrapper.unmount()
  })
})

describe('EventEditorFields conflict stash', () => {
  it('shows time, location, description, tags, calendar, rrule, and reminders', async () => {
    const form = reactive(draft({ summary: 'Server title' }))
    const conflict = draft({
      summary: 'My title',
      start: '2026-08-21T09:00',
      end: '2026-08-21T10:00',
      tzid: 'America/New_York',
      calendarId: 7,
      rrule: 'FREQ=WEEKLY',
      reminderMinutes: 15,
      location: 'Zoom',
      tags: ['work', 'sync'],
      description: 'Bring notes',
    })
    const wrapper = mountFields(form, {
      conflictDraft: conflict,
      collections: [calendar()],
    })
    await nextTick()

    const stash = wrapper.get('[data-testid="event-conflict-stash"]')
    expect(stash.text()).toContain('My title')
    expect(stash.text()).toContain('2026-08-21T09:00')
    expect(stash.text()).toContain('2026-08-21T10:00')
    expect(stash.text()).toContain('America/New_York')
    expect(stash.text()).toContain('Zoom')
    expect(stash.text()).toContain('Bring notes')
    expect(stash.text()).toContain('work')
    expect(stash.text()).toContain('sync')
    expect(stash.text()).toContain('Work')
    expect(stash.text()).toContain('FREQ=WEEKLY')
    expect(stash.text()).toContain('提前 15 分钟')
    expect(stash.text()).toContain('重新载入后保留的未保存内容')
    wrapper.unmount()
  })

  it('emits restore-conflict from the fill-back button', async () => {
    const form = reactive(draft({ summary: 'Server title' }))
    const wrapper = mountFields(form, {
      conflictDraft: draft({ summary: 'My title', location: 'Zoom' }),
    })
    await nextTick()

    await wrapper.get('[data-testid="restore-conflict"]').trigger('click')
    expect(wrapper.emitted('restore-conflict')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('EventEditorFields time presets', () => {
  it('applies 09:00 on the form start date, not system today', async () => {
    const form = reactive(
      draft({
        start: '2099-01-15T14:30',
        end: '2099-01-15T16:00',
      }),
    )
    const wrapper = mountFields(form)
    await nextTick()
    await wrapper.get('[data-testid="time-preset-morning"]').trigger('click')
    await nextTick()
    expect(form.allDay).toBe(false)
    expect(form.start).toBe('2099-01-15T09:00')
    expect(form.end).toBe('2099-01-15T10:00')
    wrapper.unmount()
  })
})

describe('EventEditorFields locked times', () => {
  it('hides date and time pickers when the slot already set the range', async () => {
    const form = reactive(draft())
    const wrapper = mountFields(form, {
      lockTimes: true,
      lockedTimeLabel: '8月21日 14:30 – 16:00',
    })
    await nextTick()
    expect(wrapper.get('[data-testid="locked-time-label"]').text()).toContain('14:30')
    expect(wrapper.find('input[type="datetime-local"]').exists()).toBe(false)
    expect(wrapper.find('input[type="date"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="time-preset-morning"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('EventEditorFields description', () => {
  it('uses the markdown editor stub for description, not a multiline SmartTextInput', async () => {
    const form = reactive(draft({ description: 'Bring notes' }))
    const wrapper = mountFields(form)
    await nextTick()

    const editor = wrapper.getComponent({ name: 'MarkdownEditor' })
    expect(editor.props('modelValue')).toBe('Bring notes')
    expect(editor.props('searchMentions')).toBe(searchMarkdownMentions)
    expect(wrapper.get('textarea').element).toBe(editor.find('textarea').element)

    await wrapper.get('textarea').setValue('**updated**')
    await nextTick()
    expect(form.description).toBe('**updated**')
    wrapper.unmount()
  })
})

describe('EventEditorFields more options', () => {
  it('opens when rrule is set, then stays closed after the user collapses it', async () => {
    const form = reactive(draft({ rrule: 'FREQ=WEEKLY' }))
    const wrapper = mountFields(form)
    await nextTick()
    const trigger = wrapper.get('[data-testid="event-more"]')
    expect(trigger.attributes('aria-expanded')).toBe('true')
    await trigger.trigger('click')
    await nextTick()
    expect(trigger.attributes('aria-expanded')).toBe('false')
    wrapper.unmount()
  })

  it('starts expanded for an empty create draft', async () => {
    const form = reactive(draft())
    const wrapper = mountFields(form)
    await nextTick()
    expect(wrapper.get('[data-testid="event-more"]').attributes('aria-expanded')).toBe('true')
    wrapper.unmount()
  })
})
