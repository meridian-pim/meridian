import { defineComponent, h, nextTick } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { Collection } from '@/api/collections'
import type { EventOccurrenceOut, EventOut } from '@/api/events'
import { fetchEvent } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import EventEditor from '@/components/calendar/EventEditor.vue'
import type { EditorSavePayload } from '@/components/calendar/EventEditor.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import { resolveUnsaved, unsavedState } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'

const { toastConflict } = vi.hoisted(() => ({
  toastConflict: vi.fn(),
}))

vi.mock('@/api/events', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/events')>()
  return {
    ...actual,
    fetchEvent: vi.fn(),
  }
})

vi.mock('@/composables/useToast', () => ({
  useToast: () => ({
    success: vi.fn(),
    error: vi.fn(),
    warning: vi.fn(),
    info: vi.fn(),
    conflict: toastConflict,
    undo: vi.fn(),
  }),
}))

const fetchEventMock = vi.mocked(fetchEvent)

const FieldsStub = defineComponent({
  name: 'EventEditorFields',
  props: {
    form: { type: Object, required: true },
    fieldErrors: { type: Object, default: () => ({}) },
    alarmComplexity: { type: String, default: 'none' },
    conflictDraft: { type: Object, default: null },
    collections: { type: Array, default: () => [] },
  },
  emits: ['update:form', 'restore-conflict'],
  setup(props, { emit, expose }) {
    expose({ isReminderDirty: () => false, markReminderPristine: () => {} })
    return () =>
      h('div', [
        h('input', {
          'data-testid': 'summary',
          value: (props.form as EventEditorDraft).summary,
          onInput: (event: Event) => {
            ;(props.form as EventEditorDraft).summary = (event.target as HTMLInputElement).value
          },
        }),
        h('span', { 'data-testid': 'start' }, (props.form as EventEditorDraft).start),
        h('span', { 'data-testid': 'end' }, (props.form as EventEditorDraft).end),
        h('span', { 'data-testid': 'tzid' }, (props.form as EventEditorDraft).tzid),
        props.conflictDraft
          ? h(
              'div',
              { 'data-testid': 'event-conflict-stash' },
              (props.conflictDraft as EventEditorDraft).summary,
            )
          : null,
        h(
          'button',
          {
            type: 'button',
            'data-testid': 'restore-conflict',
            onClick: () => emit('restore-conflict'),
          },
          'restore',
        ),
        (props.fieldErrors as Record<string, string>).summary
          ? h(
              'p',
              { 'data-testid': 'error-summary', role: 'alert' },
              (props.fieldErrors as Record<string, string>).summary,
            )
          : null,
        (props.fieldErrors as Record<string, string>).end
          ? h(
              'p',
              { 'data-testid': 'error-end', role: 'alert' },
              (props.fieldErrors as Record<string, string>).end,
            )
          : null,
      ])
  },
})

function makeEvent(over: Partial<EventOut> = {}): EventOut {
  return {
    id: 1,
    href: '/events/1',
    etag: '"e1"',
    uid: 'uid-1',
    collection_id: 1,
    component_type: 'VEVENT',
    summary: 'Standup',
    description: 'Notes',
    location: 'Zoom',
    status: 'CONFIRMED',
    classification: null,
    categories: ['work'],
    rrule: null,
    time_type: 'zoned',
    tzid: 'America/New_York',
    dtstart: '2026-08-21T13:00:00.000Z',
    dtend: '2026-08-21T14:00:00.000Z',
    tags: ['work'],
    is_recurring: false,
    undated: false,
    reminder_minutes: 15,
    alarms: [],
    unsupported_alarm_count: 0,
    priority: null,
    alarm_complexity: 'simple',
    raw_data: 'BEGIN:VEVENT',
    ...over,
  }
}

function makeOccurrence(over: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 1,
    uid: 'uid-1',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21T14:00:00.000Z',
    instance_end: '2026-08-21T15:00:00.000Z',
    summary: 'Standup',
    status: 'CONFIRMED',
    tags: ['work'],
    etag: '"e1"',
    location: 'Zoom',
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'America/New_York',
    is_recurring: false,
    has_alarms: true,
    due: null,
    priority: null,
    percent_complete: null,
    collection_name: 'Work',
    collection_color: null,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

function calendar(over: Partial<Collection> = {}): Collection {
  return {
    id: 1,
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
    etag: '"c1"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/work/',
    compat_url: '/caldav/u/work/',
    resource_count: 0,
    ...over,
  }
}

type EditorExposed = {
  isDirty: () => boolean
  save: () => Promise<boolean>
  requestClose: () => Promise<boolean>
  reloadFromServer: () => void
}

function exposed(wrapper: VueWrapper): EditorExposed {
  return wrapper.vm as unknown as EditorExposed
}

function mountEditor(
  props: {
    resourceId?: number | null
    occurrence?: EventOccurrenceOut | null
    conflictDraft?: EventEditorDraft | null
    timeZone?: string
    mode?: 'create' | 'edit'
    submitting?: boolean
    defaults?: Partial<EventEditorDraft>
    persist?: (payload: EditorSavePayload) => Promise<boolean>
  } = {},
) {
  const queryClient = createQueryClient()
  const wrapper = mount(EventEditor, {
    props: {
      open: true,
      mode: props.mode ?? 'edit',
      resourceId: props.resourceId ?? 1,
      occurrence: props.occurrence ?? null,
      collections: [calendar()],
      timeZone: props.timeZone ?? 'Asia/Shanghai',
      conflictDraft: props.conflictDraft ?? null,
      submitting: props.submitting,
      defaults: props.defaults,
      persist: props.persist,
    },
    global: {
      plugins: [[VueQueryPlugin, { queryClient }]],
      stubs: { EventEditorFields: FieldsStub },
    },
  })
  return { wrapper, queryClient }
}

describe('EventEditor hydrate and dirty refetch', () => {
  beforeEach(() => {
    fetchEventMock.mockReset()
    toastConflict.mockReset()
    fetchEventMock.mockResolvedValue(makeEvent())
  })

  it('hydrates datetime-local in the event tzid, not the user tzid', async () => {
    const { wrapper } = mountEditor({ timeZone: 'Asia/Shanghai' })
    await flushPromises()
    expect(wrapper.get('[data-testid="tzid"]').text()).toBe('America/New_York')
    expect(wrapper.get('[data-testid="start"]').text()).toBe('2026-08-21T09:00')
    expect(wrapper.get('[data-testid="end"]').text()).toBe('2026-08-21T10:00')
    wrapper.unmount()
  })

  it('merges occurrence times in the event zone', async () => {
    const { wrapper } = mountEditor({
      timeZone: 'Asia/Shanghai',
      occurrence: makeOccurrence(),
    })
    await flushPromises()
    expect(wrapper.get('[data-testid="tzid"]').text()).toBe('America/New_York')
    expect(wrapper.get('[data-testid="start"]').text()).toBe('2026-08-21T10:00')
    expect(wrapper.get('[data-testid="end"]').text()).toBe('2026-08-21T11:00')
    wrapper.unmount()
  })

  it('does not overwrite a dirty form when the same etag is refetched', async () => {
    const { wrapper, queryClient } = mountEditor()
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('Local edit')
    await nextTick()

    queryClient.setQueryData(queryKeys.events.detail(1), makeEvent({ summary: 'Remote title' }))
    await flushPromises()

    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'Local edit',
    )
    expect(toastConflict).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('toasts when the etag changes while dirty and does not apply server data', async () => {
    const { wrapper, queryClient } = mountEditor()
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('Local edit')
    await nextTick()

    queryClient.setQueryData(
      queryKeys.events.detail(1),
      makeEvent({ etag: '"e2"', summary: 'Remote title' }),
    )
    await flushPromises()

    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'Local edit',
    )
    expect(toastConflict).toHaveBeenCalledWith(
      '数据已在其它设备修改',
      expect.objectContaining({ label: '重新载入' }),
    )
    wrapper.unmount()
  })

  it('reloadFromServer hydrates even when dirty and keeps conflictDraft visible', async () => {
    const conflictDraft: EventEditorDraft = {
      summary: 'My title',
      allDay: false,
      start: '2026-08-21T09:00',
      end: '2026-08-21T10:00',
      tzid: 'America/New_York',
      calendarId: 1,
      rrule: null,
      reminderMinutes: 15,
      alarms: [],
      location: 'Zoom',
      tags: ['work'],
      description: 'Notes',
      status: 'CONFIRMED',
      priority: null,
    }
    const { wrapper, queryClient } = mountEditor({ conflictDraft })
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('Local edit')
    await nextTick()

    queryClient.setQueryData(
      queryKeys.events.detail(1),
      makeEvent({ etag: '"e2"', summary: 'Remote title' }),
    )
    await flushPromises()
    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'Local edit',
    )

    exposed(wrapper).reloadFromServer()
    await nextTick()

    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'Remote title',
    )
    expect(wrapper.get('[data-testid="event-conflict-stash"]').text()).toBe('My title')
    wrapper.unmount()
  })

  it('restore-conflict applies the stash without clearing dirty', async () => {
    const conflictDraft: EventEditorDraft = {
      summary: 'My title',
      allDay: false,
      start: '2026-08-21T09:30',
      end: '2026-08-21T10:30',
      tzid: 'America/New_York',
      calendarId: 1,
      rrule: 'FREQ=WEEKLY',
      reminderMinutes: 10,
      alarms: [],
      location: 'Office',
      tags: ['mine'],
      description: 'Stashed',
      status: 'TENTATIVE',
      priority: null,
    }
    const { wrapper, queryClient } = mountEditor({ conflictDraft })
    await flushPromises()

    await wrapper.get('[data-testid="restore-conflict"]').trigger('click')
    await nextTick()
    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'My title',
    )
    expect(wrapper.get('[data-testid="start"]').text()).toBe('2026-08-21T09:30')

    queryClient.setQueryData(
      queryKeys.events.detail(1),
      makeEvent({ etag: '"e2"', summary: 'Remote title' }),
    )
    await flushPromises()
    expect((wrapper.get('[data-testid="summary"]').element as HTMLInputElement).value).toBe(
      'My title',
    )
    wrapper.unmount()
  })
})

describe('EventEditor save loading', () => {
  beforeEach(() => {
    fetchEventMock.mockReset()
    toastConflict.mockReset()
    fetchEventMock.mockResolvedValue(makeEvent())
  })

  it('disables save and shows a busy state while submitting', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      submitting: true,
      defaults: {
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    const save = wrapper.get('button[aria-keyshortcuts="Control+S Meta+S"]')
    expect(save.attributes('disabled')).toBeDefined()
    expect(save.attributes('aria-busy')).toBe('true')
    wrapper.unmount()
  })

  it('ignores a second save click after the first emit', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      defaults: {
        summary: 'New event',
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('New event')
    await nextTick()
    const save = wrapper.get('button[aria-keyshortcuts="Control+S Meta+S"]')
    await save.trigger('click')
    await save.trigger('click')
    expect(wrapper.emitted('save')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('EventEditor validate', () => {
  beforeEach(() => {
    fetchEventMock.mockReset()
    toastConflict.mockReset()
  })

  it('shows 请填写标题 when summary is empty', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      defaults: {
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('button[aria-keyshortcuts="Control+S Meta+S"]').trigger('click')
    await nextTick()
    expect(wrapper.get('[data-testid="error-summary"]').text()).toBe('请填写标题')
    expect(wrapper.emitted('save')).toBeUndefined()
    wrapper.unmount()
  })

  it('rejects timed end at or before start', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      defaults: {
        summary: 'Meet',
        start: '2026-08-21T10:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('button[aria-keyshortcuts="Control+S Meta+S"]').trigger('click')
    await nextTick()
    expect(wrapper.get('[data-testid="error-end"]').text()).toBe('结束时间必须晚于开始时间')
    expect(wrapper.emitted('save')).toBeUndefined()
    wrapper.unmount()
  })

  it('allows all-day events that start and end on the same day', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      defaults: {
        summary: 'Meet',
        allDay: true,
        start: '2026-08-21',
        end: '2026-08-21',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('button[aria-keyshortcuts="Control+S Meta+S"]').trigger('click')
    await nextTick()
    expect(wrapper.find('[data-testid="error-end"]').exists()).toBe(false)
    expect(wrapper.emitted('save')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('EventEditor persist / requestClose', () => {
  beforeEach(() => {
    fetchEventMock.mockReset()
    toastConflict.mockReset()
    fetchEventMock.mockResolvedValue(makeEvent())
    if (unsavedState.resolve) resolveUnsaved('cancel')
  })

  it('isDirty 在改标题后为 true', async () => {
    const { wrapper } = mountEditor()
    await flushPromises()
    expect(exposed(wrapper).isDirty()).toBe(false)
    await wrapper.get('[data-testid="summary"]').setValue('Local edit')
    await nextTick()
    expect(exposed(wrapper).isDirty()).toBe(true)
    wrapper.unmount()
  })

  it('没有 persist 时 save 走 emit 并返回 true', async () => {
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      defaults: {
        summary: 'New event',
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('New event')
    await nextTick()
    await expect(exposed(wrapper).save()).resolves.toBe(true)
    expect(wrapper.emitted('save')).toHaveLength(1)
    wrapper.unmount()
  })

  it('有 persist 时 save 等它的结果，不 emit', async () => {
    const persist = vi.fn(async () => false)
    const { wrapper } = mountEditor({
      mode: 'create',
      resourceId: null,
      persist,
      defaults: {
        summary: 'New event',
        start: '2026-08-21T09:00',
        end: '2026-08-21T10:00',
        calendarId: 1,
      },
    })
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('New event')
    await nextTick()
    await expect(exposed(wrapper).save()).resolves.toBe(false)
    expect(persist).toHaveBeenCalledOnce()
    expect(wrapper.emitted('save')).toBeUndefined()
    wrapper.unmount()
  })

  it('干净 requestClose 返回 true，不弹守卫', async () => {
    const { wrapper } = mountEditor()
    await flushPromises()
    await expect(exposed(wrapper).requestClose()).resolves.toBe(true)
    expect(unsavedState.open).toBe(false)
    wrapper.unmount()
  })

  it('submitting 中 requestClose 返回 false', async () => {
    const { wrapper } = mountEditor({ submitting: true })
    await flushPromises()
    await expect(exposed(wrapper).requestClose()).resolves.toBe(false)
    wrapper.unmount()
  })

  it('脏时关闭走守卫，取消不 dismiss', async () => {
    const { wrapper } = mountEditor()
    await flushPromises()
    await wrapper.get('[data-testid="summary"]').setValue('Local edit')
    await nextTick()
    const pending = wrapper.findAll('button').find((btn) => btn.text() === '关闭')!.trigger('click')
    await nextTick()
    expect(unsavedState.open).toBe(true)
    resolveUnsaved('cancel')
    await pending
    expect(wrapper.emitted('dismiss')).toBeUndefined()
    wrapper.unmount()
  })

  it('干净点关闭 emit dismiss，不改 open', async () => {
    const { wrapper } = mountEditor()
    await flushPromises()
    await wrapper.findAll('button').find((btn) => btn.text() === '关闭')!.trigger('click')
    await flushPromises()
    expect(wrapper.emitted('dismiss')).toEqual([[]])
    expect(wrapper.emitted('update:open')).toBeUndefined()
    wrapper.unmount()
  })
})
