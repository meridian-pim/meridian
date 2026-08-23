import { defineComponent, h, onMounted } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { fetchCalendars, type Collection } from '@/api/collections'
import { fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { resolveUnsaved, unsavedState } from '@/composables/useConfirm'
import { createQueryClient } from '@/lib/query'
import { appRoutes } from '@/router/app.routes'
import { useAuthStore } from '@/stores/auth'
import CalendarView from '@/views/app/CalendarView.vue'

const { editorDirty } = vi.hoisted(() => ({
  editorDirty: { value: false },
}))

vi.mock('@/api/collections', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/collections')>()
  return { ...actual, fetchCalendars: vi.fn() }
})

vi.mock('@/api/events', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/events')>()
  return { ...actual, fetchEventOccurrences: vi.fn(), fetchEvent: vi.fn() }
})

vi.mock('@/components/calendar/EventEditor.vue', () => ({
  default: defineComponent({
    name: 'EventEditor',
    setup(_, { emit, expose }) {
      expose({
        isDirty: () => editorDirty.value,
        save: async () => true,
        requestClose: async () => !editorDirty.value,
        reloadFromServer: () => {},
      })
      return () =>
        h('div', { 'data-testid': 'item-editor' }, [
          h(
            'button',
            { type: 'button', 'data-testid': 'editor-dismiss', onClick: () => emit('dismiss') },
            '关闭',
          ),
        ])
    },
  }),
}))

const fetchCalendarsMock = vi.mocked(fetchCalendars)
const fetchOccsMock = vi.mocked(fetchEventOccurrences)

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
    ...over,
  }
}

const CalendarEngineStub = defineComponent({
  name: 'CalendarEngine',
  emits: ['dates-set', 'select', 'event-click'],
  setup(_, { emit, expose }) {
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
      updateSize() {},
    })
    return () =>
      h('div', [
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
      ])
  },
})

const EventDetailsStub = defineComponent({
  name: 'EventDetails',
  emits: ['edit', 'delete', 'copy', 'history'],
  setup(_, { emit }) {
    return () =>
      h('div', { 'data-testid': 'event-details' }, [
        h('button', {
          type: 'button',
          'data-testid': 'details-edit',
          onClick: () => emit('edit'),
        }),
      ])
  },
})

async function waitPanelGone(): Promise<void> {
  await vi.waitFor(() => {
    expect(document.querySelector('[data-testid="detail-panel"]')).toBeNull()
  })
}

async function mountView() {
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
    },
    csrf_token: 'csrf',
  })
  const router = createRouter({ history: createMemoryHistory(), routes: [appRoutes] })
  await router.push({ name: 'app-calendar', query: { view: 'month', date: '2026-08-21' } })
  await router.isReady()
  const queryClient = createQueryClient()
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
      },
    },
  })
  await flushPromises()
  return wrapper
}

describe('CalendarView 侧栏守卫', () => {
  beforeEach(() => {
    editorDirty.value = false
    if (unsavedState.resolve) resolveUnsaved('cancel')
    fetchCalendarsMock.mockReset()
    fetchOccsMock.mockReset()
    fetchCalendarsMock.mockResolvedValue({ items: [calendar()], next_cursor: null })
    fetchOccsMock.mockResolvedValue([occ(), occ({ id: 2, uid: 'uid-2', summary: 'Other' })])
  })

  it('脏草稿换条会走守卫，取消仍留在编辑器', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-select"]').trigger('click')
    await flushPromises()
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

  it('脏草稿开新建会走守卫', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-select"]').trigger('click')
    await flushPromises()
    editorDirty.value = true

    await wrapper.get('[data-testid="stub-select"]').trigger('click')
    await flushPromises()
    expect(unsavedState.open).toBe(true)
    resolveUnsaved('cancel')
    await flushPromises()
    expect(wrapper.find('[data-testid="item-editor"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('干净换条不问，关掉编辑只开详情', async () => {
    const wrapper = await mountView()
    await wrapper.get('[data-testid="stub-select"]').trigger('click')
    await flushPromises()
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
})
