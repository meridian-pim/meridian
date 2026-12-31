import { defineComponent, h, onMounted } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import {
  clearEventOverlay,
  copyEvent,
  createEvent,
  fetchEvent,
  fetchEventOccurrences,
  patchEvent,
  type EventOccurrenceOut,
} from '@/api/events'
import { fetchTasks, type TaskOccurrenceOut } from '@/api/tasks'
import { fetchCalendarRecords, type CalendarTimeRecordOut } from '@/api/time'
import type { CalendarOverlapMode } from '@/api/types'
import { recurrenceScopeState, resolveRecurrenceScope } from '@/components/calendar/recurrenceScope'
import { resolveUnsaved, unsavedState } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { queryKeys } from '@/api/queryKeys'
import { appRoutes } from '@/router/app.routes'
import { useAuthStore } from '@/stores/auth'
import { CALENDAR_FILTER_STORAGE_KEY, useCalendarFilterStore } from '@/stores/calendarFilter'
import { CALENDAR_TASKS_STORAGE_KEY, useUiStore } from '@/stores/ui'
import CalendarView from '@/views/app/CalendarView.vue'

const { editorDirty, editorMounted, revertMock } = vi.hoisted(() => ({
  editorDirty: { value: false },
  editorMounted: vi.fn(),
  revertMock: vi.fn(),
}))

vi.mock('@/api/time', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/time')>()
  return { ...actual, fetchCalendarRecords: vi.fn().mockResolvedValue([]) }
})

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/events', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/events')>()
  return {
    ...actual,
    fetchEventOccurrences: vi.fn(),
    fetchEvent: vi.fn(),
    createEvent: vi.fn(),
    copyEvent: vi.fn(),
    patchEvent: vi.fn(),
    clearEventOverlay: vi.fn(),
  }
})

vi.mock('@/api/tasks', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/tasks')>()
  return { ...actual, fetchTasks: vi.fn() }
})

vi.mock('@/components/calendar/EventEditor.vue', () => ({
  default: defineComponent({
    name: 'EventEditor',
    props: {
      resourceId: { type: [Number, String], default: null },
      mode: { type: String, default: 'create' },
      defaults: Object,
      persist: { type: Function, default: undefined },
    },
    setup(props, { emit, expose }) {
      onMounted(editorMounted)
      expose({
        isDirty: () => editorDirty.value,
        save: async () => true,
        requestClose: async () => !editorDirty.value,
        reloadFromServer: () => {},
      })
      return () =>
        h(
          'div',
          {
            'data-testid': 'item-editor',
            'data-resource-id': props.resourceId == null ? '' : String(props.resourceId),
            'data-mode': props.mode,
          },
          [
            h(
              'button',
              { type: 'button', 'data-testid': 'editor-dismiss', onClick: () => emit('dismiss') },
              '关闭',
            ),
            h(
              'button',
              {
                type: 'button',
                'data-testid': 'editor-save',
                onClick: () =>
                  void (props.persist as ((payload: unknown) => Promise<boolean>) | undefined)?.({
                    mode: 'edit',
                    resourceId: props.resourceId,
                    etag: '"e1"',
                    body: { summary: 'Patched overlay' },
                    draft: {
                      summary: 'Patched overlay',
                      location: '',
                      tags: [],
                      status: 'CONFIRMED',
                    },
                  }),
              },
              '保存',
            ),
            h(
              'button',
              {
                type: 'button',
                'data-testid': 'editor-create',
                onClick: () =>
                  void (props.persist as ((payload: unknown) => Promise<boolean>) | undefined)?.({
                    mode: 'create',
                    body: { summary: 'Created' },
                  }),
              },
              '创建',
            ),
          ],
        )
    },
  }),
}))

const fetchCalendarsMock = vi.mocked(fetchCalendars)
const fetchOccsMock = vi.mocked(fetchEventOccurrences)
const fetchEventMock = vi.mocked(fetchEvent)
const createEventMock = vi.mocked(createEvent)
const fetchTasksMock = vi.mocked(fetchTasks)
const copyEventMock = vi.mocked(copyEvent)
const patchEventMock = vi.mocked(patchEvent)
const clearEventOverlayMock = vi.mocked(clearEventOverlay)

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
    calendar_timezone: 'Asia/Shanghai',
    writable: true,
    etag: '"c1"',
    sync_seq: 1,
    dav_url: '/dav/calendars/u/work/',
    compat_url: '/caldav/u/work/',
    resource_count: 0,
    ...over,
  }
}

function occ(over: Partial<EventOccurrenceOut> = {}): EventOccurrenceOut {
  return {
    id: 1,
    uid: 'uid-1',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21T01:00:00.000Z',
    instance_end: '2026-08-21T02:00:00.000Z',
    summary: 'Standup',
    status: 'CONFIRMED',
    tags: [],
    etag: '"e1"',
    location: null,
    time_type: 'zoned',
    is_all_day: false,
    tzid: 'Asia/Shanghai',
    is_recurring: false,
    has_alarms: false,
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

function taskOcc(over: Partial<TaskOccurrenceOut> = {}): TaskOccurrenceOut {
  return {
    id: 7,
    uid: 'todo-7',
    collection_id: 1,
    recurrence_id: null,
    instance_start: '2026-08-21',
    instance_end: '2026-08-22',
    summary: 'Buy milk',
    status: 'NEEDS-ACTION',
    tags: [],
    etag: '"t7"',
    location: null,
    time_type: 'date',
    is_all_day: true,
    tzid: null,
    is_recurring: false,
    has_alarms: false,
    due: '2026-08-21',
    priority: null,
    percent_complete: 0,
    collection_name: 'Work',
    collection_color: null,
    undated: false,
    overlay: 'none',
    overlay_hidden: false,
    ...over,
  }
}

const TaskEditPanelStub = defineComponent({
  name: 'TaskEditPanel',
  props: {
    open: { type: Boolean, default: false },
    taskId: { type: [Number, null], default: null },
  },
  setup(props, { expose }) {
    expose({
      isDirty: () => false,
      save: async () => true,
    })
    return () =>
      props.open
        ? h('div', {
            'data-testid': 'task-edit-panel',
            'data-task-id': props.taskId == null ? '' : String(props.taskId),
          })
        : null
  },
})

const CalendarEngineStub = defineComponent({
  name: 'CalendarEngine',
  props: {
    overlapMode: { type: String, default: 'overlay' },
    events: { type: Array, default: () => [] },
  },
  emits: ['dates-set', 'select', 'event-click', 'event-drop'],
  setup(props, { emit, expose }) {
    onMounted(() => {
      emit('dates-set', {
        view: 'month',
        date: '2026-08-21',
        activeStart: '2026-08-01T00:00:00.000Z',
        activeEnd: '2026-09-01T00:00:00.000Z',
      })
    })
    expose({
      controller: { getButtonState: () => ({}) },
      applyView() {},
      goToday() {},
      goPrev() {},
      goNext() {},
      unselect() {},
      selectRange() {},
    })
    return () =>
      h('div', { 'data-testid': 'calendar-engine', 'data-overlap-mode': props.overlapMode }, [
        h('button', {
          type: 'button',
          'data-testid': 'stub-select',
          onClick: () =>
            emit('select', {
              start: '2026-08-21T01:00:00.000Z',
              end: '2026-08-21T02:00:00.000Z',
              allDay: false,
              jsEvent: null,
            }),
        }),
        h('button', {
          type: 'button',
          'data-testid': 'stub-event-1',
          onClick: () =>
            emit('event-click', {
              id: '1',
              el: document.createElement('div'),
              jsEvent: new MouseEvent('click'),
            }),
        }),
        h('button', {
          type: 'button',
          'data-testid': 'stub-event-2',
          onClick: () =>
            emit('event-click', {
              id: '2',
              el: document.createElement('div'),
              jsEvent: new MouseEvent('click'),
            }),
        }),
        h('button', {
          type: 'button',
          'data-testid': 'stub-task-7',
          onClick: () =>
            emit('event-click', {
              id: 'task:7',
              el: document.createElement('div'),
              jsEvent: new MouseEvent('click'),
            }),
        }),
        h('button', {
          type: 'button',
          'data-testid': 'stub-drop-2',
          onClick: () =>
            emit('event-drop', {
              id: '2::20260821T010000Z',
              start: '2026-08-21T03:00:00.000Z',
              end: '2026-08-21T04:00:00.000Z',
              allDay: false,
              revert: revertMock,
            }),
        }),
      ])
  },
})

const EventDetailsStub = defineComponent({
  name: 'EventDetails',
  props: {
    occurrence: { type: Object, required: true },
    relatedEvents: { type: Array, default: () => [] },
    relatedTasks: { type: Array, default: () => [] },
  },
  emits: ['edit', 'delete', 'copy', 'history', 'overlay-cleared', 'related-event', 'related-task'],
  setup(props, { emit }) {
    return () =>
      h(
        'div',
        {
          'data-testid': 'stub-event-details',
          'data-occurrence-id': String((props.occurrence as EventOccurrenceOut).id),
        },
        [
          h('button', {
            type: 'button',
            'data-testid': 'details-edit',
            onClick: () => emit('edit'),
          }),
          h('button', {
            type: 'button',
            'data-testid': 'details-copy',
            onClick: () => emit('copy'),
          }),
          h('button', {
            type: 'button',
            'data-testid': 'clear-overlay',
            onClick: () => emit('overlay-cleared'),
          }),
          (props.relatedEvents.length > 0 || props.relatedTasks.length > 0) &&
            h('div', { 'data-testid': 'details-related-section' }, [
              ...(props.relatedEvents as EventOccurrenceOut[]).map((item) =>
                h(
                  'button',
                  {
                    type: 'button',
                    'data-testid': `details-related-event-${item.id}`,
                    onClick: () => emit('related-event', item),
                  },
                  item.summary ?? '',
                ),
              ),
              ...(props.relatedTasks as TaskOccurrenceOut[]).map((item) =>
                h(
                  'button',
                  {
                    type: 'button',
                    'data-testid': `details-related-task-${item.id}`,
                    onClick: () => emit('related-task', item),
                  },
                  item.summary ?? '',
                ),
              ),
            ]),
        ],
      )
  },
})

const CollectionPickerStub = defineComponent({
  name: 'CollectionPicker',
  props: {
    modelValue: { type: [Number, null], default: null },
    collections: { type: Array, default: () => [] },
  },
  emits: ['update:modelValue'],
  setup(props, { emit }) {
    return () =>
      h('div', { 'data-testid': 'copy-picker' }, [
        h('span', { 'data-testid': 'copy-target' }, String(props.modelValue ?? '')),
        ...(props.collections as Collection[]).map((item) =>
          h(
            'button',
            {
              type: 'button',
              'data-testid': `copy-cal-${item.id}`,
              onClick: () => emit('update:modelValue', item.id),
            },
            item.name,
          ),
        ),
      ])
  },
})

const DialogStub = defineComponent({
  name: 'CopyDialogStub',
  props: { open: { type: Boolean, default: false } },
  setup(props, { slots }) {
    return () => (props.open ? h('div', { 'data-testid': 'copy-dialog' }, slots.default?.()) : null)
  },
})

function passthrough(name: string) {
  return defineComponent({
    name,
    setup(_, { slots }) {
      return () => h('div', slots.default?.())
    },
  })
}

async function waitPanelGone(): Promise<void> {
  await vi.waitFor(() => {
    expect(document.querySelector('[data-testid="detail-panel"]')).toBeNull()
  })
}

async function mountView(
  overlapMode: CalendarOverlapMode = 'overlay',
  queryClient = createQueryClient(),
  query: Record<string, string> = { view: 'month', date: '2026-08-21' },
) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().applySession({
    user: {
      id: 1,
      username: 'loong',
      display_name: 'Loong',
      email: null,
      is_admin: false,
      default_tzid: 'Asia/Shanghai',
      week_start: 1,
      calendar_overlap_mode: overlapMode,
    },
    csrf_token: 'csrf',
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-calendar', query })
  await router.isReady()
  queryClient.setDefaultOptions({ queries: { retry: false } })
  const wrapper = mount(CalendarView, {
    attachTo: document.body,
    global: {
      plugins: [pinia, router, [VueQueryPlugin, { queryClient }]],
      stubs: {
        CalendarEngine: CalendarEngineStub,
        EventDetails: EventDetailsStub,
        HistoryDrawer: true,
        RecurrenceScopeDialog: true,
        ItemContextMenu: true,
        CalendarToolbar: true,
        TaskEditPanel: TaskEditPanelStub,
        CollectionPicker: CollectionPickerStub,
        Dialog: DialogStub,
        DialogContent: passthrough('DialogContent'),
        DialogHeader: passthrough('DialogHeader'),
        DialogTitle: passthrough('DialogTitle'),
        DialogDescription: passthrough('DialogDescription'),
        DialogFooter: passthrough('DialogFooter'),
      },
    },
  })
  await flushPromises()
  return wrapper
}

async function selectCreateEvent(wrapper: Awaited<ReturnType<typeof mountView>>): Promise<void> {
  await wrapper.get('[data-testid="stub-select"]').trigger('click')
  await flushPromises()
  const menu = document.querySelector('[data-testid="create-kind-menu"]')
  const eventBtn = menu?.querySelectorAll('button')[0]
  expect(eventBtn).toBeTruthy()
  eventBtn!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
  await flushPromises()
}

describe('CalendarView 侧栏守卫', () => {
  beforeEach(() => {
    editorDirty.value = false
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
    if (unsavedState.resolve) resolveUnsaved('cancel')
    fetchCalendarsMock.mockReset()
    fetchOccsMock.mockReset()
    fetchTasksMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchOccsMock.mockResolvedValue([occ(), occ({ id: 2, uid: 'uid-2', summary: 'Other' })])
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  it('冷启动等待日历后只消费一次新建意图并带入项目', async () => {
    const queryClient = createQueryClient()
    editorMounted.mockClear()
    let finish!: (value: Awaited<ReturnType<typeof fetchCalendars>>) => void
    fetchCalendarsMock.mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve
      }),
    )
    const wrapper = await mountView('overlay', queryClient, { new: '1', project: '9' })
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(false)
    expect(wrapper.vm.$route.query.new).toBe('1')
    finish({ items: [calendar()], next_cursor: null })
    await flushPromises()
    await flushPromises()
    expect(wrapper.vm.$route.query.new).toBeUndefined()
    expect(wrapper.findComponent({ name: 'EventEditor' }).props('defaults')).toMatchObject({
      projectId: 9,
    })
    await wrapper.get('[data-testid="editor-dismiss"]').trigger('click')
    await vi.waitFor(() =>
      expect(wrapper.findComponent({ name: 'EventEditor' }).exists()).toBe(false),
    )
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections.calendar })
    await flushPromises()
    expect(editorMounted).toHaveBeenCalledTimes(1)
    expect(wrapper.findComponent({ name: 'EventEditor' }).exists()).toBe(false)
    wrapper.unmount()
  })

  it('脏草稿换条会走守卫，取消仍留在编辑器', async () => {
    const wrapper = await mountView()
    await selectCreateEvent(wrapper)
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)
    editorDirty.value = true

    await wrapper.get('[data-testid="stub-event-2"]').trigger('click')
    await flushPromises()
    expect(unsavedState.open).toBe(true)
    resolveUnsaved('cancel')
    await flushPromises()
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('创建中再拖选只改时间，不弹守卫', async () => {
    const wrapper = await mountView()
    await selectCreateEvent(wrapper)
    editorDirty.value = true

    await wrapper.get('[data-testid="stub-select"]').trigger('click')
    await flushPromises()
    expect(unsavedState.open).toBe(false)
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('干净换条不问，关掉编辑只开详情', async () => {
    const wrapper = await mountView()
    await selectCreateEvent(wrapper)
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)

    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()
    expect(unsavedState.open).toBe(false)
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('关闭整栏后没有详情层', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(true)

    await wrapper.get('[data-testid="details-edit"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(false)

    await wrapper.get('[data-testid="detail-overlay"]').trigger('click')
    await flushPromises()
    await waitPanelGone()
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(false)
    expect(document.querySelector('[data-testid="detail-panel"]')).toBeNull()
    wrapper.unmount()
  })

  it.each([false, true])(
    '创建后关闭详情时丢弃未完成的定位（关闭后打开其他事件：%s）',
    async (openOther) => {
      const queryClient = createQueryClient()
      const wrapper = await mountView('overlay', queryClient)
      const created = occ({ id: 3, uid: 'uid-3', summary: 'Created' })
      let finishQuery!: (value: EventOccurrenceOut[]) => void
      fetchOccsMock
        .mockResolvedValueOnce([occ(), occ({ id: 2, uid: 'uid-2', summary: 'Other' }), created])
        .mockImplementationOnce(
          () =>
            new Promise((resolve) => {
              finishQuery = resolve
            }),
        )
      createEventMock.mockResolvedValueOnce({ id: 3 } as never)
      fetchEventMock.mockImplementationOnce(async () => {
        void queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
        return {
          ...created,
          dtstart: created.instance_start,
          dtend: created.instance_end,
          alarm_complexity: 'none',
        } as never
      })
      await selectCreateEvent(wrapper)
      await wrapper.get('[data-testid="editor-create"]').trigger('click')
      await vi.waitFor(() => {
        expect(
          wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id'),
        ).toBe('3')
        expect(finishQuery).toBeTypeOf('function')
      })
      await wrapper.get('[data-testid="detail-overlay"]').trigger('click')
      await flushPromises()
      await waitPanelGone()
      if (openOther) {
        await wrapper.get('[data-testid="stub-event-2"]').trigger('click')
        await flushPromises()
        expect(
          wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id'),
        ).toBe('2')
      }
      finishQuery([occ(), occ({ id: 2, uid: 'uid-2', summary: 'Other' }), created])
      await flushPromises()
      if (openOther) {
        expect(
          wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id'),
        ).toBe('2')
      } else {
        expect(wrapper.find('[data-testid="stub-event-details"]').exists()).toBe(false)
      }
      wrapper.unmount()
    },
  )

  it('创建定位不写临时 id，关闭详情不抢占进行中的页面导航', async () => {
    const wrapper = await mountView()
    let finishNavigation!: () => void
    const waiting = new Promise<void>((resolve) => {
      finishNavigation = resolve
    })
    const router = wrapper.vm.$router
    let createdIdNavigation = false
    let navigationWaiting = false
    const stopGuard = router.beforeEach(async (to) => {
      if (to.query.id === '3') createdIdNavigation = true
      if (to.name === 'app-tasks') {
        navigationWaiting = true
        await waiting
      }
    })
    const created = occ({ id: 3, uid: 'uid-3', summary: 'Created' })
    createEventMock.mockResolvedValueOnce({ id: 3 } as never)
    fetchOccsMock.mockResolvedValue([
      occ(),
      occ({ id: 2, uid: 'uid-2', summary: 'Other' }),
      created,
    ])
    fetchEventMock.mockResolvedValueOnce({
      ...created,
      dtstart: created.instance_start,
      dtend: created.instance_end,
      alarm_complexity: 'none',
    } as never)
    await selectCreateEvent(wrapper)
    await wrapper.get('[data-testid="editor-create"]').trigger('click')
    await vi.waitFor(() => {
      expect(
        wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id'),
      ).toBe('3')
    })
    expect(createdIdNavigation).toBe(false)
    const navigation = router.push({ name: 'app-tasks' })
    await vi.waitFor(() => expect(navigationWaiting).toBe(true))
    await wrapper.get('[data-testid="detail-overlay"]').trigger('click')
    await flushPromises()
    await waitPanelGone()
    finishNavigation()
    await navigation
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('app-tasks')
    expect(router.currentRoute.value.query.id).toBeUndefined()
    expect(wrapper.find('[data-testid="stub-event-details"]').exists()).toBe(false)
    stopGuard()
    wrapper.unmount()
  })

  it('外部事件深链仍能解析并打开对应详情', async () => {
    const wrapper = await mountView('overlay', createQueryClient(), {
      view: 'month',
      date: '2026-08-21',
      id: '2',
    })
    await vi.waitFor(() => {
      expect(
        wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id'),
      ).toBe('2')
    })
    wrapper.unmount()
  })

  it('覆盖恢复成功后关闭详情，不再发起旧清除请求', async () => {
    clearEventOverlayMock.mockReset()
    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="clear-overlay"]').trigger('click')
    await flushPromises()
    await waitPanelGone()
    expect(clearEventOverlayMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('点待办开待办侧栏，不当事件', async () => {
    fetchTasksMock.mockResolvedValue({ items: [taskOcc()], next_cursor: null })
    const wrapper = await mountView()
    useUiStore().setCalendarShowTasks(true)
    await flushPromises()
    await wrapper.get('[data-testid="stub-task-7"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="task-edit-panel"]').attributes('data-task-id')).toBe('7')
    expect(wrapper.find('[data-testid="event-details"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('CalendarView 重叠模式', () => {
  it.each(['overlay', 'separate', 'readable'] as const)(
    '把账号模式 %s 传给日历引擎',
    async (overlapMode) => {
      const wrapper = await mountView(overlapMode)
      expect(wrapper.get('[data-testid="calendar-engine"]').attributes('data-overlap-mode')).toBe(
        overlapMode,
      )
      wrapper.unmount()
    },
  )
})

describe('CalendarView 隐藏覆盖层', () => {
  it('只在明确选中时显示已隐藏项目，关闭后重新过滤', async () => {
    localStorage.removeItem(CALENDAR_FILTER_STORAGE_KEY)
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchOccsMock.mockResolvedValue([occ(), occ({ id: 4, uid: 'hidden', overlay_hidden: true })])
    fetchTasksMock.mockResolvedValue({
      items: [taskOcc({ overlay_hidden: true })],
      next_cursor: null,
    })
    const wrapper = await mountView()
    useUiStore().setCalendarShowTasks(true)
    await flushPromises()
    const quick = wrapper.getComponent({ name: 'EventQuickFilters' })
    const events = () =>
      (wrapper.getComponent(CalendarEngineStub).props('events') as { id: string }[]).map(
        (row) => row.id,
      )
    expect(events()).toEqual(['1'])
    for (const showHidden of [true, false]) {
      quick.vm.$emit('apply', { ...quick.props(), showHidden })
      await flushPromises()
      expect(events()).toEqual(showHidden ? ['1', '4', 'task:7'] : ['1'])
    }
    wrapper.unmount()
  })

  it('多段工时按自身区间出现，隐藏来源或关闭工时后同步移除', async () => {
    const start = '2026-08-20T22:00:00.000Z'
    const end = '2026-08-21T02:00:00.000Z'
    const segment = (id: number, linked: number | null): CalendarTimeRecordOut => ({
      id,
      description: 'Segment',
      started_at: start,
      ended_at: end,
      linked_collection_id: linked == null ? null : 1,
      linked_hidden: linked === 2,
      linked_resource_id: linked,
      linked_component_type: linked ? 'VEVENT' : null,
      linked_summary: null,
      planned_end_at: null,
      goal_polarity: null,
      target_ended_at: null,
      reminded_at: null,
      overrun_reminded_at: null,
      created_at: start,
      updated_at: end,
    })
    vi.mocked(fetchCalendarRecords).mockResolvedValueOnce([
      segment(1, 1),
      segment(2, 1),
      segment(3, 2),
      segment(4, null),
      segment(5, 999),
    ])
    localStorage.removeItem(CALENDAR_FILTER_STORAGE_KEY)
    fetchCalendarsMock.mockResolvedValue({
      items: [calendar(), calendar({ id: 2 })],
      next_cursor: null,
    })
    fetchOccsMock.mockResolvedValue([occ(), occ({ id: 2, overlay_hidden: true })])
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
    const wrapper = await mountView()
    const ids = () =>
      (wrapper.getComponent(CalendarEngineStub).props('events') as { id: string }[]).map(
        (item) => item.id,
      )
    expect(ids()).toEqual(['1', 'time:1', 'time:2', 'time:4', 'time:5'])
    expect(fetchTasksMock).toHaveBeenCalledWith(
      expect.objectContaining({ include_completed: true, include_undated: false }),
      expect.anything(),
    )
    useCalendarFilterStore().setVisible(2, false)
    await flushPromises()
    expect(ids()).toContain('time:5')
    useCalendarFilterStore().setVisible(2, true)
    useCalendarFilterStore().setVisible(1, false)
    await flushPromises()
    expect(ids()).toEqual(['time:4'])
    useCalendarFilterStore().setVisible(2, false)
    await flushPromises()
    expect(ids()).toEqual(['time:4'])
    useCalendarFilterStore().setVisible(2, true)
    useUiStore().setCalendarShowTimeRecords(false)
    await flushPromises()
    expect(ids()).toEqual([])
    useUiStore().setCalendarShowTimeRecords(true)
    useCalendarFilterStore().setVisible(1, true)
    wrapper.unmount()
  })

  it('过滤事件和待办，并在查询失效后反映恢复及撤销', async () => {
    localStorage.removeItem(CALENDAR_FILTER_STORAGE_KEY)
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    let hidden = true
    fetchOccsMock.mockImplementation(async () => [
      occ(),
      occ({ id: 2, uid: 'uid-2', overlay: 'hide', overlay_hidden: hidden }),
    ])
    fetchTasksMock.mockImplementation(async () => ({
      items: [
        taskOcc(),
        taskOcc({ id: 8, uid: 'todo-8', overlay: 'hide', overlay_hidden: hidden }),
      ],
      next_cursor: null,
    }))
    const queryClient = createQueryClient()
    const wrapper = await mountView('overlay', queryClient)
    useUiStore().setCalendarShowTasks(true)
    await flushPromises()
    const ids = () =>
      (wrapper.getComponent(CalendarEngineStub).props('events') as { id: string }[]).map(
        (item) => item.id,
      )
    expect(ids()).toEqual(expect.arrayContaining(['1', 'task:7']))
    expect(ids()).not.toContain('2')
    expect(ids()).not.toContain('task:8')

    hidden = false
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
      queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all }),
    ])
    await flushPromises()
    expect(ids()).toEqual(expect.arrayContaining(['2', 'task:8']))

    hidden = true
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
      queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all }),
    ])
    await flushPromises()
    expect(ids()).not.toContain('2')
    expect(ids()).not.toContain('task:8')
    wrapper.unmount()
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
  })
})

describe('CalendarView 详情关联项', () => {
  beforeEach(() => {
    editorDirty.value = false
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
    localStorage.removeItem(CALENDAR_FILTER_STORAGE_KEY)
    fetchCalendarsMock.mockReset()
    fetchOccsMock.mockReset()
    fetchTasksMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
  })

  it('排除当前事件和隐藏日历，并独立加载待办；点关联项打开原有详情', async () => {
    fetchOccsMock.mockResolvedValue([
      occ(),
      occ({ id: 2, uid: 'uid-2', summary: 'Visible overlap' }),
      occ({ id: 3, uid: 'uid-3', collection_id: 2, summary: 'Hidden overlap' }),
    ])
    fetchTasksMock.mockResolvedValue({
      items: [
        taskOcc({
          instance_start: '2026-08-21T01:15:00.000Z',
          instance_end: '2026-08-21T01:45:00.000Z',
          is_all_day: false,
          time_type: 'zoned',
          tzid: 'Asia/Shanghai',
          due: null,
        }),
      ],
      next_cursor: null,
    })

    const wrapper = await mountView()
    useCalendarFilterStore().setVisible(2, false)
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()

    expect(fetchOccsMock).toHaveBeenCalledWith(
      expect.objectContaining({
        start: '2026-08-21T00:00:00.000Z',
        end: '2026-08-21T03:00:00.000Z',
      }),
      expect.anything(),
    )
    expect(fetchTasksMock).toHaveBeenCalledWith(
      expect.objectContaining({
        view: 'all',
        start: '2026-08-21T00:00:00.000Z',
        end: '2026-08-21T03:00:00.000Z',
        include_undated: false,
      }),
      expect.anything(),
    )
    expect(wrapper.find('[data-testid="details-related-event-1"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="details-related-event-2"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="details-related-event-3"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="details-related-task-7"]').exists()).toBe(true)

    await wrapper.get('[data-testid="details-related-event-2"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="stub-event-details"]').attributes('data-occurrence-id')).toBe(
      '2',
    )

    await wrapper.get('[data-testid="details-related-task-7"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="task-edit-panel"]').attributes('data-task-id')).toBe('7')
    wrapper.unmount()
  })

  it('查询窗口内只有相近但不重叠的事件时不展示关联区', async () => {
    fetchOccsMock.mockResolvedValue([
      occ(),
      occ({
        id: 2,
        uid: 'uid-2',
        summary: 'Nearby, not overlapping',
        instance_start: '2026-08-21T02:30:00.000Z',
        instance_end: '2026-08-21T03:00:00.000Z',
      }),
    ])
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })

    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-testid="details-related-section"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('当前事件只与待办重叠时仍展示关联区', async () => {
    fetchOccsMock.mockResolvedValue([occ()])
    fetchTasksMock.mockResolvedValue({
      items: [
        taskOcc({
          instance_start: '2026-08-21T01:15:00.000Z',
          instance_end: '2026-08-21T01:45:00.000Z',
          is_all_day: false,
          time_type: 'zoned',
          tzid: 'Asia/Shanghai',
          due: null,
        }),
      ],
      next_cursor: null,
    })

    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-testid="details-related-section"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="details-related-task-7"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('全天事件按用户时区中的同一天取候选', async () => {
    fetchOccsMock.mockResolvedValue([
      occ({
        time_type: 'date',
        is_all_day: true,
        instance_start: '2026-08-20T16:00:00.000Z',
        instance_end: '2026-08-21T16:00:00.000Z',
      }),
      occ({
        id: 2,
        uid: 'uid-2',
        summary: 'Same Shanghai date',
        instance_start: '2026-08-21T01:00:00.000Z',
        instance_end: '2026-08-21T02:00:00.000Z',
      }),
      occ({
        id: 3,
        uid: 'uid-3',
        summary: 'Multi-day event started the day before',
        time_type: 'date',
        is_all_day: true,
        instance_start: '2026-08-19T16:00:00.000Z',
        instance_end: '2026-08-21T16:00:00.000Z',
      }),
    ])
    fetchTasksMock.mockResolvedValue({ items: [taskOcc()], next_cursor: null })

    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()

    expect(fetchOccsMock).toHaveBeenCalledWith(
      expect.objectContaining({
        start: '2026-08-20T16:00:00.000Z',
        end: '2026-08-21T16:00:00.000Z',
      }),
      expect.anything(),
    )
    expect(wrapper.find('[data-testid="details-related-event-2"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="details-related-event-3"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="details-related-task-7"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('CalendarView 复制', () => {
  beforeEach(() => {
    editorDirty.value = false
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
    if (unsavedState.resolve) resolveUnsaved('cancel')
    fetchCalendarsMock.mockReset()
    fetchOccsMock.mockReset()
    fetchTasksMock.mockReset()
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
    copyEventMock.mockReset()
    copyEventMock.mockResolvedValue({
      id: 99,
      href: '/events/99',
      etag: '"c99"',
      uid: 'uid-copy',
      collection_id: 2,
    })
  })

  it('默认目标是侧栏第一本可见可写日历，同源也可复制', async () => {
    fetchCalendarsMock.mockResolvedValue({
      items: [
        calendar({ id: 1, slug: 'hidden', name: 'Hidden' }),
        calendar({ id: 2, slug: 'visible', name: 'Visible' }),
      ],
      next_cursor: null,
    })
    fetchOccsMock.mockResolvedValue([
      occ({ id: 2, uid: 'uid-2', collection_id: 2, collection_name: 'Visible' }),
    ])

    const wrapper = await mountView()
    useCalendarFilterStore().setVisible(1, false)

    await wrapper.get('[data-testid="stub-event-2"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="details-copy"]').trigger('click')
    await flushPromises()

    expect(document.body.textContent).toContain('源日历')
    expect(document.body.textContent).toContain('Visible')
    expect(document.querySelector('[data-testid="copy-target"]')?.textContent).toBe('2')

    await wrapper.get('[data-testid="copy-confirm"]').trigger('click')
    await flushPromises()
    expect(copyEventMock).toHaveBeenCalledWith(2, 2)
    const editor = wrapper.get('[data-testid="item-editor"]')
    expect(editor.attributes('data-mode')).toBe('edit')
    expect(editor.attributes('data-resource-id')).toBe('99')
    wrapper.unmount()
  })

  it('复制到未勾选的日历会勾上并打开新条编辑', async () => {
    fetchCalendarsMock.mockResolvedValue({
      items: [
        calendar({ id: 1, slug: 'work', name: 'Work' }),
        calendar({ id: 2, slug: 'home', name: 'Home' }),
      ],
      next_cursor: null,
    })
    fetchOccsMock.mockResolvedValue([occ()])

    const wrapper = await mountView()
    const filter = useCalendarFilterStore()
    filter.setVisible(2, false)
    expect(filter.isVisible(2)).toBe(false)

    await wrapper.get('[data-testid="stub-event-1"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-testid="details-copy"]').trigger('click')
    await flushPromises()
    expect(document.querySelector('[data-testid="copy-target"]')?.textContent).toBe('1')

    await wrapper.get('[data-testid="copy-cal-2"]').trigger('click')
    await wrapper.get('[data-testid="copy-confirm"]').trigger('click')
    await flushPromises()

    expect(copyEventMock).toHaveBeenCalledWith(1, 2)
    expect(filter.isVisible(2)).toBe(true)
    expect(wrapper.get('[data-testid="item-editor"]').attributes('data-resource-id')).toBe('99')
    wrapper.unmount()
  })
})

function externalCalendar(over: Partial<Collection> = {}): Collection {
  return calendar({
    id: 2,
    slug: 'ext',
    name: 'Ext',
    source_type: 'external',
    writable: false,
    ...over,
  })
}

describe('CalendarView 只读覆盖层', () => {
  beforeEach(() => {
    editorDirty.value = false
    revertMock.mockReset()
    localStorage.removeItem(CALENDAR_TASKS_STORAGE_KEY)
    if (unsavedState.resolve) resolveUnsaved('cancel')
    if (recurrenceScopeState.resolve) resolveRecurrenceScope(null)
    fetchCalendarsMock.mockReset()
    fetchOccsMock.mockReset()
    fetchTasksMock.mockReset()
    copyEventMock.mockReset()
    patchEventMock.mockReset()
    fetchTasksMock.mockResolvedValue({ items: [], next_cursor: null })
    fetchCalendarsMock.mockResolvedValue({
      items: [calendar(), externalCalendar()],
      next_cursor: null,
    })
    patchEventMock.mockResolvedValue({
      id: 2,
      href: '/events/2',
      etag: '"e2"',
      uid: 'uid-2',
      collection_id: 2,
    })
    copyEventMock.mockResolvedValue({
      id: 99,
      href: '/events/99',
      etag: '"c99"',
      uid: 'uid-copy',
      collection_id: 1,
    })
  })

  it('只读事件能保存覆盖且详情里仍有复制', async () => {
    fetchOccsMock.mockResolvedValue([
      occ({
        id: 2,
        uid: 'uid-2',
        collection_id: 2,
        collection_name: 'Ext',
        overlay: 'none',
      }),
    ])

    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-event-2"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="details-copy"]').exists()).toBe(true)

    await wrapper.get('[data-testid="details-edit"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-testid="item-editor"]').attributes('data-mode')).toBe('edit')
    expect(wrapper.get('[data-testid="item-editor"]').attributes('data-resource-id')).toBe('2')

    await wrapper.get('[data-testid="editor-save"]').trigger('click')
    await flushPromises()
    expect(patchEventMock).toHaveBeenCalledWith(2, { summary: 'Patched overlay' }, '"e1"')
    expect(wrapper.find('[data-testid="details-copy"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('拖重复只读事件会问范围并 PATCH overlay', async () => {
    fetchOccsMock.mockResolvedValue([
      occ({
        id: 2,
        uid: 'uid-2',
        collection_id: 2,
        collection_name: 'Ext',
        is_recurring: true,
        recurrence_id: '20260821T010000Z',
        overlay: 'none',
      }),
    ])

    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-drop-2"]').trigger('click')
    await flushPromises()
    expect(recurrenceScopeState.open).toBe(true)
    resolveRecurrenceScope('this')
    await flushPromises()
    expect(patchEventMock).toHaveBeenCalledWith(
      2,
      expect.objectContaining({
        dtstart: '2026-08-21T03:00:00.000Z',
        dtend: '2026-08-21T04:00:00.000Z',
        scope: 'this',
        recurrence_id: '20260821T010000Z',
      }),
      '"e1"',
    )
    expect(revertMock).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
