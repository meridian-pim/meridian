<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useQuickSource } from '@/components/shell/quickContext'
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize, useNow } from '@vueuse/core'
import { CalendarDays } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { fetchCalendars, isReadonlyCollection, type Collection } from '@/api/collections'
import { isApiError } from '@/api/client'
import {
  copyEvent,
  createEvent,
  deleteEvent,
  fetchEvent,
  fetchEventOccurrences,
  isRecurrenceSplit,
  patchEvent,
  restoreDeletedEvent,
  type EventOccurrenceOut,
} from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchCalendarRecords } from '@/api/time'
import { completeTask, patchTask, type TaskOccurrenceOut } from '@/api/tasks'
import CalendarToolbar from '@/components/calendar/CalendarToolbar.vue'
import EventQuickFilters from '@/components/calendar/EventQuickFilters.vue'
import EventEditor from '@/components/calendar/EventEditor.vue'
import EventDetails from '@/components/calendar/EventDetails.vue'
import type { EditorSavePayload } from '@/components/calendar/EventEditor.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import RecurrenceScopeDialog from '@/components/calendar/RecurrenceScopeDialog.vue'
import {
  fetchTaskOccurrencesInWindow,
  parseTaskCalendarEventId,
  taskCalendarEventId,
  taskToCalendarEvent,
} from '@/components/calendar/taskCalendar'
import {
  parseTimeCalendarEventId,
  timeRecordToCalendarEvent,
} from '@/components/calendar/timeCalendar'
import {
  calendarQuery,
  parseAgendaFilters,
  agendaFilterQuery,
  parseCalendarDate,
  parseCalendarEventId,
  parseCalendarQuery,
  todayInZone,
} from '@/components/calendar/date'
import { eventDayKey } from '@/lib/datetime'
import { firstVisibleWritableCalendarId } from '@/components/calendar/eventCreate'
import {
  rangeCoversAnchorDate,
  resolveCalendarOverlayDeepLink,
  resolveEventDeepLink,
} from '@/components/calendar/deepLink'
import {
  fcRangeToFormTimes,
  fcRangeToTimeFields,
  formTimesToFcSelect,
  timeFieldsFromOccurrence,
  undoTargetFromWrite,
} from '@/components/calendar/eventPatch'
import {
  formatCalendarRange,
  isoToDateInput,
  snappedCreateTimes,
} from '@/components/calendar/eventTime'
import CreateKindMenu from '@/components/calendar/CreateKindMenu.vue'
import {
  canOverlayEdit,
  calendarOccurrenceRange,
  eventToOccurrence,
  occurrenceEventId,
  occurrenceRangesOverlap,
  occurrenceToCalendarEvent,
  parseOccurrenceEventId,
  relatedOccurrenceWindow,
} from '@/components/calendar/occurrence'
import { promptRecurrenceScopeIfNeeded } from '@/components/calendar/recurrenceScope'
import {
  loadCalendarEngine,
  type CalendarDatesSet,
  type CalendarEventChange,
  type CalendarEventClick,
  type CalendarSelectRange,
  type CalendarToolbarController,
  type CalendarViewName,
} from '@/components/calendar'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import TaskEditPanel from '@/components/tasks/TaskEditPanel.vue'
import TaskRecurrenceScopeDialog from '@/components/tasks/RecurrenceScopeDialog.vue'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'
import { omitNewQuery } from '@/components/shell/createNav'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import { Button } from '@/components/ui/button'
import { CollectionPicker } from '@/components/form'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { DrawerHeader } from '@/components/ui/drawer'
import { useHotkeys } from '@/composables/useHotkeys'
import { useToast } from '@/composables/useToast'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useAuthStore } from '@/stores/auth'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useUiStore } from '@/stores/ui'
import { isPlaceholderRefreshing } from '@/lib/query'

const CalendarEngine = defineAsyncComponent(() => loadCalendarEngine())

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const filter = useCalendarFilterStore()
const ui = useUiStore()
const toasts = useToast()
const queryClient = useQueryClient()
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)
const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const weekStart = computed(() => auth.user?.week_start ?? 1)
const calendarOverlapMode = computed(() => auth.user?.calendar_overlap_mode ?? 'overlay')

const parsed = parseCalendarQuery(route.query, timeZone.value)
const view = ref<CalendarViewName>(parsed.view)
const date = ref(parsed.date)
const pendingEventId = ref<number | null>(parsed.eventId)
const pendingCreatedEvent = ref(false)
const highlightedOccurrenceId = ref<string | null>(null)
const range = ref<{ start: string; end: string } | null>(null)

const agendaFilters = parseAgendaFilters(route.query)
const selectedCalendars = ref(agendaFilters.calendarIds)
const selectedTags = ref(agendaFilters.tags)
const selectedQuery = ref(agendaFilters.q)
function queryProject(raw: unknown): number | null {
  if (typeof raw !== 'string' || !/^\d+$/.test(raw)) return null
  const id = Number(raw)
  return Number.isSafeInteger(id) && id > 0 ? id : null
}
const projectId = ref(queryProject(route.query.project))
const selectedPriorities = ref(agendaFilters.priorities)

function arraysEqual(
  a: readonly number[] | readonly string[],
  b: readonly number[] | readonly string[],
): boolean {
  if (a.length !== b.length) return false
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false
  }
  return true
}

function replaceAgendaFilters(
  nextCalendarIds: number[],
  nextTagNames: string[],
  nextQuery: string,
  nextPriorities: typeof selectedPriorities.value,
): void {
  const filterQuery = agendaFilterQuery(nextCalendarIds, nextTagNames, nextQuery, nextPriorities)
  const current = route.query
  const nextCals = filterQuery.cals
  const nextTagQuery = filterQuery.tag
  const currentParsed = parseAgendaFilters(current)
  if (
    queryProject(current.project) === projectId.value &&
    arraysEqual(currentParsed.calendarIds, nextCalendarIds) &&
    arraysEqual(currentParsed.tags, nextTagNames) &&
    currentParsed.q === nextQuery &&
    arraysEqual(currentParsed.priorities, nextPriorities)
  ) {
    return
  }
  void router.replace({
    query: {
      ...current,
      project: projectId.value ? String(projectId.value) : undefined,
      cals: nextCals,
      tag: nextTagQuery,
      q: filterQuery.q,
      priority: filterQuery.priority,
    },
  })
}

const engineRef = ref<{
  controller: CalendarToolbarController
  applyView: (view: CalendarViewName) => void
  goToday: () => void
  goPrev: () => void
  goNext: () => void
  unselect: () => void
  selectRange: (start: string, end: string, allDay: boolean) => void
  zoomIn: () => void
  zoomOut: () => void
  canZoomIn: boolean
  canZoomOut: boolean
} | null>(null)

const timeGridZoom = computed(() => view.value === 'week' || view.value === 'day')

const editorSaving = ref(false)
const previewOcc = ref<EventOccurrenceOut | null>(null)
const contextOpen = ref(false)
const contextPos = ref({ x: 0, y: 0 })
const detailOpen = ref(false)
const detailOcc = ref<EventOccurrenceOut | null>(null)
const editorOpen = ref(false)
const editorMode = ref<'create' | 'edit'>('create')
const editorDefaults = ref<Partial<EventEditorDraft>>({})
const editorLockTimes = ref(false)
const editorLockedTimeLabel = ref('')
const editorResourceId = ref<number | string | null>(null)
const editorRef = ref<{
  isDirty: () => boolean
  save: () => Promise<boolean>
  requestClose: () => Promise<boolean>
  reloadFromServer: () => void
  applyCreateTimes?: (partial: Partial<EventEditorDraft>) => void
} | null>(null)
const taskPanelOpen = ref(false)
const selectedTask = ref<TaskOccurrenceOut | null>(null)
const createdTaskId = ref<number | string | null>(null)
const taskCreateDefaults = ref<{
  allDay: boolean
  dtstart: string | null
  due: string | null
  tzid: string
} | null>(null)
const createKindOpen = ref(false)
const createKindPos = ref({ x: 0, y: 0 })
const pendingCreateRange = ref<CalendarSelectRange | null>(null)
const syncingSelectFromForm = ref(false)
const taskPanelRef = ref<{
  isDirty: () => boolean
  save: () => Promise<boolean>
} | null>(null)
const { confirmLeave } = useUnsavedGuard({
  isDirty: () =>
    (editorOpen.value && (editorRef.value?.isDirty() ?? false)) ||
    (taskPanelOpen.value && (taskPanelRef.value?.isDirty() ?? false)),
  save: async () => {
    if (editorOpen.value) return editorRef.value?.save() ?? false
    if (taskPanelOpen.value) return taskPanelRef.value?.save() ?? false
    return false
  },
})
const conflictDraft = ref<EventEditorDraft | null>(null)
const historyOpen = ref(false)
const copyOpen = ref(false)
const copyTarget = ref<number | null>(null)
const lastEventEl = ref<HTMLElement | null>(null)

watch(timeZone, (tz) => {
  if (parseCalendarDate(route.query.date)) return
  const next = todayInZone(tz)
  if (date.value !== next) date.value = next
})

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const collections = computed(() => calendarsQuery.data.value?.items ?? [])
const collectionsById = computed(() => {
  const map = new Map<number, Collection>()
  for (const item of collections.value) map.set(item.id, item)
  return map
})

const writableCalendars = computed(() =>
  collections.value.filter((item) => !isReadonlyCollection(item)),
)

function defaultCreateCalendarId(): number | null {
  return (
    firstVisibleWritableCalendarId(
      writableCalendars.value.map((item) => item.id),
      (id) => filter.isVisible(id),
    ) ??
    firstVisibleWritableCalendarId(
      collections.value.map((item) => item.id),
      (id) => filter.isVisible(id),
    )
  )
}

function defaultWritableCalendarId(): number | null {
  return firstVisibleWritableCalendarId(
    writableCalendars.value.map((item) => item.id),
    (id) => filter.isVisible(id),
  )
}

const copySourceCollection = computed(() =>
  collectionOf(previewOcc.value ?? detailOcc.value ?? null),
)

const eventsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() => {
    return queryKeys.events.list({
      start: range.value?.start ?? date.value,
      end: range.value?.end ?? date.value,
      ...(projectId.value ? { project_id: projectId.value } : {}),
      ...(selectedCalendars.value.length > 0 ? { calendars: selectedCalendars.value } : {}),
      ...(selectedTags.value.length > 0 ? { tags_any: selectedTags.value } : {}),
      ...(selectedQuery.value ? { q: selectedQuery.value } : {}),
      ...(selectedPriorities.value.length > 0 ? { priority: selectedPriorities.value } : {}),
    })
  }),
  queryFn: ({ queryKey, signal }) => {
    const window = queryKey[1]
    if (!window.start || !window.end) return Promise.resolve([] as EventOccurrenceOut[])
    const params: Parameters<typeof fetchEventOccurrences>[0] = {
      start: window.start,
      end: window.end,
    }
    if (window.project_id) params.project_id = window.project_id
    if (window.calendars?.length) params.calendars = window.calendars.map(String)
    if (window.tags_any?.length) params.tags_any = [...window.tags_any]
    if (window.q) params.q = window.q
    if (window.priority?.length) params.priority = [...window.priority]
    return fetchEventOccurrences(params, signal)
  },
  enabled: computed(() => range.value !== null),
})

const openedRecordId = ref<number | null>(null)
// 显示隐藏项只对本次日历会话生效，切换身份立即恢复私密状态。
const showHidden = ref(false)
const hiddenManagerOpen = ref(false)
watch(
  () => auth.user?.id,
  () => {
    projectId.value = null
    showHidden.value = false
    hiddenManagerOpen.value = false
    openedRecordId.value = null
  },
)
const occurrences = computed(() =>
  (eventsQuery.data.value ?? []).filter((item) => showHidden.value || !item.overlay_hidden),
)

const tasksQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      shape: 'occurrences',
      start: range.value?.start ?? date.value,
      end: range.value?.end ?? date.value,
      filters: {
        ...(projectId.value ? { projectId: projectId.value } : {}),
        includeCompleted: true,
        includeUndated: false,
        calendars: selectedCalendars.value,
        tags: selectedTags.value,
        q: selectedQuery.value,
        priority: selectedPriorities.value,
      },
    }),
  ),
  queryFn: ({ queryKey, signal }) => {
    const window = queryKey[1]
    if (!window.start || !window.end) return Promise.resolve([] as TaskOccurrenceOut[])
    const filters = window.filters as {
      includeCompleted: boolean
      includeUndated: boolean
      calendars: number[]
      tags: string[]
      q: string
      priority: typeof selectedPriorities.value
    }
    return fetchTaskOccurrencesInWindow({ start: window.start, end: window.end }, signal, filters)
  },
  enabled: computed(() => ui.calendarShowTasks && range.value !== null),
})

const relatedWindow = computed(() => {
  const occurrence = detailOpen.value ? detailOcc.value : null
  if (!occurrence) return null
  return relatedOccurrenceWindow(occurrence, timeZone.value)
})

const relatedEventsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() => queryKeys.events.list(relatedWindow.value ?? {})),
  queryFn: ({ queryKey, signal }) => {
    const window = queryKey[1]
    return window.start && window.end
      ? fetchEventOccurrences({ start: window.start, end: window.end }, signal)
      : Promise.resolve([])
  },
  enabled: computed(() => relatedWindow.value !== null),
})

const visibleRelatedEvents = computed(() => {
  const occurrence = detailOcc.value
  if (!detailOpen.value || !occurrence) return []

  const currentId = occurrenceEventId(occurrence)
  return (relatedEventsQuery.data.value ?? []).filter(
    (item) =>
      !item.overlay_hidden &&
      filter.isVisible(item.collection_id) &&
      occurrenceEventId(item) !== currentId,
  )
})

const relatedTasksQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      shape: 'occurrences',
      include_undated: false,
      ...relatedWindow.value,
    }),
  ),
  queryFn: ({ queryKey, signal }) => {
    const window = queryKey[1]
    return window.start && window.end
      ? fetchTaskOccurrencesInWindow({ start: window.start, end: window.end }, signal, {
          includeUndated: false,
        })
      : Promise.resolve([])
  },
  enabled: computed(() => relatedWindow.value !== null),
})

const visibleRelatedTasks = computed(() =>
  (relatedTasksQuery.data.value ?? []).filter(
    (item) => !item.overlay_hidden && filter.isVisible(item.collection_id),
  ),
)

const overlappingRelatedItems = computed(() => {
  const occurrence = detailOcc.value
  if (!detailOpen.value || !occurrence) return { events: [], tasks: [] }

  const currentRange = calendarOccurrenceRange(occurrence, timeZone.value)
  if (!currentRange) return { events: [], tasks: [] }
  const overlaps = (item: EventOccurrenceOut | TaskOccurrenceOut) => {
    const itemRange = calendarOccurrenceRange(item, timeZone.value)
    return (
      itemRange !== null && !itemRange.allDay && occurrenceRangesOverlap(currentRange, itemRange)
    )
  }
  return {
    events: visibleRelatedEvents.value.filter(overlaps),
    tasks: visibleRelatedTasks.value.filter(overlaps),
  }
})

const relatedCalendarItems = computed(() => overlappingRelatedItems.value)

const taskOccurrences = computed(() =>
  ui.calendarShowTasks
    ? (tasksQuery.data.value ?? []).filter((item) => showHidden.value || !item.overlay_hidden)
    : [],
)

const collectionsAllHidden = computed(
  () =>
    collections.value.length > 0 && collections.value.every((item) => !filter.isVisible(item.id)),
)

const recordsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(
    () =>
      [
        ...queryKeys.time.all,
        'calendar',
        {
          ...range.value,
          account: auth.user?.id,
          include_hidden: showHidden.value,
          ...(projectId.value ? { project_id: projectId.value } : {}),
        },
      ] as const,
  ),
  queryFn: ({ queryKey, signal }) => {
    const { start, end, include_hidden } = queryKey[2]
    if (!start || !end) return Promise.resolve([])
    return fetchCalendarRecords(
      {
        start,
        end,
        include_hidden,
        ...(queryKey[2].project_id ? { project_id: queryKey[2].project_id } : {}),
      },
      signal,
    )
  },
  enabled: computed(() => ui.calendarShowTimeRecords && range.value !== null),
  refetchInterval: (query) => (query.state.data?.some((item) => !item.ended_at) ? 60_000 : false),
})

// 关联归属会在覆盖、移动和恢复时变化，来源校验不能复用旧筛选的占位数据。
const clock = useNow({ interval: 30_000 })
const timeRecords = computed(() => {
  if (!ui.calendarShowTimeRecords || !range.value) return []
  const records = recordsQuery.data.value ?? []
  if (!records.length) return []
  return records.filter((record) => {
    const calendarId = record.linked_collection_id
    // 归属来自宿主核验的关联源，与计划是否出现在本页、待办图层是否打开无关。
    if (record.linked_hidden && !showHidden.value) return false
    if (record.linked_resource_id != null && calendarId == null) return false
    if (calendarId != null && !filter.isVisible(calendarId)) return false
    if (
      selectedCalendars.value.length &&
      (calendarId == null || !selectedCalendars.value.includes(calendarId))
    )
      return false
    const start = Date.parse(record.started_at)
    const end = record.ended_at ? Date.parse(record.ended_at) : clock.value.getTime()
    return Number.isFinite(start) && Number.isFinite(end) && start < end
  })
})

watch([view, date, timeZone, showHidden], () => {
  openedRecordId.value = null
})
const openedRecord = computed(() =>
  timeRecords.value.find((record) => record.id === openedRecordId.value),
)
watch(openedRecord, (record) => {
  if (!record) openedRecordId.value = null
})

const selectedTaskWritable = computed(() => {
  const task = selectedTask.value
  if (!task) return false
  return canOverlayEdit(task, collectionsById.value.get(task.collection_id))
})

const activeCalendarEventId = computed((): string | null => {
  if (taskPanelOpen.value && selectedTask.value) {
    return taskCalendarEventId(selectedTask.value)
  }
  const occ = previewOcc.value ?? detailOcc.value
  if (occ && (detailOpen.value || editorOpen.value)) {
    return occurrenceEventId(occ)
  }
  return null
})

const calendarEvents = computed(() => {
  const activeId = activeCalendarEventId.value
  const events = occurrences.value
    .filter((occ) => filter.isVisible(occ.collection_id))
    .map((occ) => {
      const id = occurrenceEventId(occ)
      return {
        ...occurrenceToCalendarEvent(
          occ,
          collectionsById.value.get(occ.collection_id),
          timeZone.value,
          { highlighted: highlightedOccurrenceId.value === id },
        ),
        selected: activeId === id,
      }
    })
  const tasks = taskOccurrences.value
    .filter((task) => filter.isVisible(task.collection_id))
    .map((task) => {
      const mapped = taskToCalendarEvent(
        task,
        collectionsById.value.get(task.collection_id),
        timeZone.value,
      )
      if (!mapped) return null
      return { ...mapped, selected: activeId === mapped.id }
    })
    .filter((item): item is NonNullable<typeof item> => item != null)
  const records = timeRecords.value.map((record) => {
    const source = record.linked_collection_id
    const collection = source == null ? undefined : collectionsById.value.get(source)
    return {
      ...timeRecordToCalendarEvent(record, record.ended_at == null ? clock.value : undefined),
      overlayHidden: record.linked_hidden,
      calendarName: collection?.name,
      color: collection?.color ?? undefined,
    }
  })
  return [...events, ...tasks, ...records]
})

const toolbarLabels = computed(() => ({
  today: t('app.calendar.today'),
  prev: t('app.calendar.prev'),
  next: t('app.calendar.next'),
  month: t('app.calendar.view.month'),
  week: t('app.calendar.view.week'),
  day: t('app.calendar.view.day'),
  agenda: t('app.calendar.view.agenda'),
  views: t('app.calendar.view.views'),
}))

const fcLocale = computed(() => (locale.value.startsWith('zh') ? 'zh-cn' : 'en'))

function replaceQuery(
  nextView: CalendarViewName,
  nextDate: string,
  nextEventId: number | null = null,
): void {
  const next = calendarQuery(nextView, nextDate, nextEventId)
  const current = route.query
  const currentId = parseCalendarEventId(current.id)
  if (
    current.view === next.view &&
    current.date === next.date &&
    currentId === nextEventId &&
    current.calendar == null
  ) {
    return
  }
  void router.replace({
    query: {
      ...current,
      view: next.view,
      date: next.date,
      id: next.id,
      calendar: undefined,
    },
  })
}

function clearEventHighlight(): void {
  highlightedOccurrenceId.value = null
  pendingEventId.value = null
  pendingCreatedEvent.value = false
}

function tryApplyEventDeepLink(): void {
  const id = pendingEventId.value
  if (id == null) return
  if (range.value == null) return
  if (!rangeCoversAnchorDate(range.value, date.value, timeZone.value)) return
  if (eventsQuery.isFetching.value) return
  if (eventsQuery.isError.value) return

  const result = resolveEventDeepLink({
    eventId: id,
    anchorDate: date.value,
    occurrences: occurrences.value,
    isCollectionVisible: (collectionId) => filter.isVisible(collectionId),
    timeZone: timeZone.value,
  })

  pendingEventId.value = null
  pendingCreatedEvent.value = false
  replaceQuery(view.value, date.value, null)

  if (result.status === 'miss') {
    toasts.info(t('app.calendar.deepLink.missing'))
    return
  }

  if (result.revealCollection) {
    filter.setVisible(result.occurrence.collection_id, true)
    toasts.info(t('app.calendar.deepLink.revealed'))
  }
  highlightedOccurrenceId.value = occurrenceEventId(result.occurrence)
  previewOcc.value = result.occurrence
  detailOcc.value = result.occurrence
  detailOpen.value = true
}

watch(
  () => route.query,
  (query) => {
    const next = parseCalendarQuery(query, timeZone.value)
    if (next.view !== view.value) view.value = next.view
    if (next.date !== date.value) date.value = next.date
    projectId.value = queryProject(query.project)
    const filters = parseAgendaFilters(query)
    if (!arraysEqual(selectedCalendars.value, filters.calendarIds)) {
      selectedCalendars.value = filters.calendarIds
    }
    if (!arraysEqual(selectedTags.value, filters.tags)) {
      selectedTags.value = filters.tags
    }
    if (selectedQuery.value !== filters.q) selectedQuery.value = filters.q
    if (!arraysEqual(selectedPriorities.value, filters.priorities)) {
      selectedPriorities.value = filters.priorities
    }
    if (next.eventId != null) {
      pendingCreatedEvent.value = false
      if (query.date == null) {
        void resolveEventReference(next.eventId)
        return
      }
      pendingEventId.value = next.eventId
      highlightedOccurrenceId.value = null
    }
  },
)

watch(
  [selectedCalendars, selectedTags, selectedQuery, selectedPriorities, projectId],
  ([nextCalendars, nextTags, nextQuery, nextPriorities]) => {
    replaceAgendaFilters(nextCalendars, nextTags, nextQuery, nextPriorities)
  },
)

async function applyCalendarFilters(filters: {
  projectId?: number | null
  showTasks: boolean
  showTimeRecords: boolean
  showHidden: boolean
  calendarIds: number[]
  tags: string[]
  q: string
  priorities: typeof selectedPriorities.value
}): Promise<void> {
  if (!filters.showTasks && taskPanelOpen.value) {
    if (!(await confirmLeave())) return
    closeTaskPanel()
  }
  if (filters.showTasks !== ui.calendarShowTasks) ui.setCalendarShowTasks(filters.showTasks)
  if (filters.showTimeRecords !== ui.calendarShowTimeRecords) {
    ui.setCalendarShowTimeRecords(filters.showTimeRecords)
  }
  projectId.value = filters.projectId ?? null
  showHidden.value = filters.showHidden
  selectedCalendars.value = filters.calendarIds
  selectedTags.value = filters.tags
  selectedQuery.value = filters.q
  selectedPriorities.value = filters.priorities
}

async function resolveEventReference(id: number): Promise<void> {
  pendingCreatedEvent.value = false
  pendingEventId.value = null
  try {
    const event = await fetchEvent(id)
    if (!event.dtstart) throw new Error('missing event start')
    const eventDate = isoToDateInput(event.dtstart, timeZone.value)
    date.value = eventDate
    pendingEventId.value = id
    replaceQuery(view.value, eventDate, id)
  } catch {
    toasts.info(t('app.calendar.deepLink.missing'))
  }
}

watch(
  () => route.query.calendar,
  (raw) => {
    if (raw == null) return
    const result = resolveCalendarOverlayDeepLink({
      raw,
      isCollectionVisible: (id) => filter.isVisible(id),
    })
    if (result) {
      filter.setVisible(result.collectionId, true)
      if (result.reveal) toasts.info(t('app.calendar.deepLink.revealed'))
    }
    void router.replace({
      query: {
        ...route.query,
        calendar: undefined,
      },
    })
  },
  { immediate: true },
)

watch([view, date], ([nextView, nextDate]) => {
  replaceQuery(nextView, nextDate, pendingCreatedEvent.value ? null : pendingEventId.value)
})

watch(
  () => [
    pendingEventId.value,
    occurrences.value,
    eventsQuery.isFetching.value,
    eventsQuery.isError.value,
    range.value,
    date.value,
  ],
  () => {
    tryApplyEventDeepLink()
  },
)

onMounted(() => {
  if (route.query.new === '1' || route.query.new === 'true') return
  if (pendingEventId.value != null && route.query.date == null) {
    void resolveEventReference(pendingEventId.value)
  } else {
    replaceQuery(view.value, date.value, pendingEventId.value)
  }
})

// 冷启动先规范日期和视图。日历加载成功后才消费新建参数，刷新列表不重复打开。
watch(
  [() => route.query.new, calendarsQuery.isSuccess, readOnly],
  async ([intent, ready]) => {
    if (readOnly.value || !ready || (intent !== '1' && intent !== 'true')) return
    const owner = auth.user?.id
    const failed = await router.replace({ query: omitNewQuery(route.query) })
    if (!failed && route.name === 'app-calendar' && owner === auth.user?.id) await openCreate()
  },
  { immediate: true, flush: 'post' },
)

function onDatesSet(info: CalendarDatesSet): void {
  // FC 重新收到事件数据时也可能重复派发相同窗口，避免触发无穷重排。
  if (range.value?.start === info.activeStart && range.value.end === info.activeEnd) return
  range.value = { start: info.activeStart, end: info.activeEnd }
}

function setView(next: CalendarViewName): void {
  if (next !== view.value) clearEventHighlight()
  view.value = next
  engineRef.value?.applyView(next)
}

function onToday(): void {
  clearEventHighlight()
  date.value = todayInZone(timeZone.value)
  engineRef.value?.goToday()
}

function onPrev(): void {
  clearEventHighlight()
  engineRef.value?.goPrev()
}

function onNext(): void {
  clearEventHighlight()
  engineRef.value?.goNext()
}

function onDateJump(nextDate: string): void {
  clearEventHighlight()
  date.value = nextDate
}

useQuickSource(() => ({
  ...defaultCreateTimes(),
  calendar:
    selectedCalendars.value.length === 1 ? selectedCalendars.value[0] : defaultCreateCalendarId(),
  project: projectId.value,
}))
useHotkeys({
  viewMonth: () => {
    if (!calendarNavLocked()) setView('month')
  },
  viewWeek: () => {
    if (!calendarNavLocked()) setView('week')
  },
  viewDay: () => {
    if (!calendarNavLocked()) setView('day')
  },
  viewAgenda: () => {
    if (!calendarNavLocked()) setView('agenda')
  },
  prev: () => {
    if (!calendarNavLocked()) onPrev()
  },
  next: () => {
    if (!calendarNavLocked()) onNext()
  },
  today: () => {
    if (!calendarNavLocked()) onToday()
  },
  escape: () => {
    if (!(editorOpen.value || detailOpen.value)) return false
    void onPanelOpenChange(false)
    return true
  },
})

function syncEngineSelectFromDraft(
  draft: Pick<EventEditorDraft, 'start' | 'end' | 'allDay' | 'tzid'>,
): void {
  const mapped = formTimesToFcSelect(
    draft.start,
    draft.end,
    draft.allDay,
    draft.tzid || timeZone.value,
  )
  if (!mapped) return
  syncingSelectFromForm.value = true
  try {
    engineRef.value?.selectRange(mapped.start, mapped.end, mapped.allDay)
  } finally {
    syncingSelectFromForm.value = false
  }
}

function onCreateDraftChange(draft: EventEditorDraft): void {
  if (!editorOpen.value || editorMode.value !== 'create') return
  syncEngineSelectFromDraft(draft)
}

function onSelect(rangeInfo: CalendarSelectRange): void {
  if (syncingSelectFromForm.value) return
  if (collections.value.length === 0) {
    toasts.error(t('app.calendar.noWritable'))
    engineRef.value?.unselect()
    return
  }
  clearEventHighlight()

  if (editorOpen.value && editorMode.value === 'create') {
    const times = fcRangeToFormTimes(
      rangeInfo.start,
      rangeInfo.end,
      rangeInfo.allDay,
      timeZone.value,
    )
    editorRef.value?.applyCreateTimes?.({
      allDay: rangeInfo.allDay,
      start: times.start,
      end: times.end,
      tzid: timeZone.value,
    })
    return
  }

  if (taskPanelOpen.value && selectedTask.value == null) {
    const times = fcRangeToFormTimes(
      rangeInfo.start,
      rangeInfo.end,
      rangeInfo.allDay,
      timeZone.value,
    )
    taskCreateDefaults.value = {
      allDay: rangeInfo.allDay,
      dtstart: times.start || null,
      due: times.end || null,
      tzid: timeZone.value,
    }
    syncEngineSelectFromDraft({
      start: times.start,
      end: times.end,
      allDay: rangeInfo.allDay,
      tzid: timeZone.value,
    })
    return
  }

  pendingCreateRange.value = rangeInfo
  createKindPos.value = {
    x: rangeInfo.jsEvent?.clientX ?? 0,
    y: rangeInfo.jsEvent?.clientY ?? 0,
  }
  createKindOpen.value = true
}

function rangeToCreateDefaults(rangeInfo: CalendarSelectRange): Partial<EventEditorDraft> {
  const times = fcRangeToFormTimes(rangeInfo.start, rangeInfo.end, rangeInfo.allDay, timeZone.value)
  return {
    allDay: rangeInfo.allDay,
    start: times.start,
    end: times.end,
    tzid: timeZone.value,
    calendarId: defaultCreateCalendarId(),
  }
}

async function onCreateKindEvent(): Promise<void> {
  const range = pendingCreateRange.value
  if (!range) return
  await openCreate(rangeToCreateDefaults(range), false)
}

async function onCreateKindTask(): Promise<void> {
  const range = pendingCreateRange.value
  if (!range) return
  if (!(await confirmLeave())) {
    engineRef.value?.unselect()
    return
  }
  createKindOpen.value = false
  pendingCreateRange.value = null
  closeEntirePanel()
  const times = fcRangeToFormTimes(range.start, range.end, range.allDay, timeZone.value)
  taskCreateDefaults.value = {
    allDay: range.allDay,
    dtstart: times.start || null,
    due: times.end || null,
    tzid: timeZone.value,
  }
  selectedTask.value = null
  taskPanelOpen.value = true
  syncEngineSelectFromDraft({
    start: times.start,
    end: times.end,
    allDay: range.allDay,
    tzid: timeZone.value,
  })
}

function onCreateKindDismiss(): void {
  pendingCreateRange.value = null
  engineRef.value?.unselect()
}

function occurrenceByEventId(eventId: string): EventOccurrenceOut | undefined {
  const parsedId = parseOccurrenceEventId(eventId)
  return occurrences.value.find((occ) => {
    if (occ.id !== parsedId.resourceId) return false
    return (occ.recurrence_id ?? null) === parsedId.recurrenceId
  })
}

function collectionOf(occ: EventOccurrenceOut | null): Collection | undefined {
  if (!occ) return undefined
  return collectionsById.value.get(occ.collection_id)
}

function taskByCalendarId(eventId: string): TaskOccurrenceOut | undefined {
  const parsed = parseTaskCalendarEventId(eventId)
  if (!parsed) return undefined
  return taskOccurrences.value.find((task) => {
    if (task.id !== parsed.resourceId) return false
    return (task.recurrence_id ?? null) === parsed.recurrenceId
  })
}

function closeTaskPanel(): void {
  taskPanelOpen.value = false
  selectedTask.value = null
  createdTaskId.value = null
  taskCreateDefaults.value = null
}

function onTaskCreated(payload: { id: number | string; due: string | null }): void {
  selectedTask.value = null
  createdTaskId.value = payload.id
  taskCreateDefaults.value = null
}

async function openTaskPanel(task: TaskOccurrenceOut): Promise<void> {
  if (
    taskPanelOpen.value &&
    selectedTask.value &&
    selectedTask.value.id === task.id &&
    (selectedTask.value.recurrence_id ?? null) === (task.recurrence_id ?? null)
  ) {
    return
  }
  if (!(await confirmLeave())) return
  closeEntirePanel()
  createdTaskId.value = null
  selectedTask.value = task
  taskPanelOpen.value = true
}

async function onTaskToggle(item: TaskOccurrenceOut, completed: boolean): Promise<void> {
  if (!canOverlayEdit(item, collectionsById.value.get(item.collection_id))) {
    return
  }
  let scope: 'this' | 'this_and_future' | 'all' = 'all'
  if (item.is_recurring) {
    const chosen = await askRecurrenceScope(Boolean(item.recurrence_id))
    if (!chosen) return
    scope = chosen
  }
  try {
    if (completed) {
      await completeTask(item.id, {
        scope,
        recurrenceId: item.recurrence_id,
        etag: item.etag,
      })
    } else {
      await patchTask(
        item.id,
        {
          status: 'NEEDS-ACTION',
          percent_complete: 0,
          completed: null,
          scope,
          recurrence_id: item.recurrence_id,
        },
        item.etag,
      )
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
  } catch (error) {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

function isOccReadonly(occ: EventOccurrenceOut | null): boolean {
  if (!occ) return true
  const collection = collectionOf(occ)
  return collection ? isReadonlyCollection(collection) : true
}

function canOccOverlayEdit(occ: EventOccurrenceOut | null): boolean {
  return canOverlayEdit(occ, occ ? collectionOf(occ) : undefined)
}

function calendarNavLocked(): boolean {
  return editorOpen.value || detailOpen.value || taskPanelOpen.value
}

async function openOccurrenceDetails(occ: EventOccurrenceOut): Promise<void> {
  if (
    detailOpen.value &&
    !editorOpen.value &&
    detailOcc.value &&
    occurrenceEventId(detailOcc.value) === occurrenceEventId(occ)
  ) {
    return
  }
  if (!(await confirmLeave())) return
  closeTaskPanel()
  clearEventHighlight()
  previewOcc.value = occ
  detailOcc.value = occ
  contextOpen.value = false
  editorOpen.value = false
  historyOpen.value = false
  detailOpen.value = true
}

function onEventClick(click: CalendarEventClick): void {
  const actual = parseTimeCalendarEventId(click.id)
  if (actual) {
    lastEventEl.value = click.el
    openedRecordId.value = actual.resourceId
    return
  }
  if (calendarEvents.value.find((item) => item.id === click.id)?.overlayHidden) {
    hiddenManagerOpen.value = true
    return
  }
  const task = taskByCalendarId(click.id)
  if (task) {
    lastEventEl.value = click.el
    void openTaskPanel(task)
    return
  }
  const occ = occurrenceByEventId(click.id)
  if (!occ) return
  lastEventEl.value = click.el
  if (detailOpen.value && detailOcc.value && occurrenceEventId(detailOcc.value) === click.id) return
  void openOccurrenceDetails(occ)
}

function onRelatedEventClick(occurrence: EventOccurrenceOut): void {
  void openOccurrenceDetails(occurrence)
}

function onRelatedTaskClick(task: TaskOccurrenceOut): void {
  void openTaskPanel(task)
}

function onEventContextMenu(click: CalendarEventClick): void {
  if (
    parseTimeCalendarEventId(click.id) ||
    parseTaskCalendarEventId(click.id) ||
    calendarEvents.value.some((item) => item.id === click.id && item.overlayHidden)
  ) {
    onEventClick(click)
    return
  }
  const occ = occurrenceByEventId(click.id)
  if (!occ) return
  lastEventEl.value = click.el
  previewOcc.value = occ
  contextPos.value = { x: click.jsEvent.clientX, y: click.jsEvent.clientY }
  contextOpen.value = true
}

function editFromDetails(): void {
  if (!detailOcc.value) return
  previewOcc.value = detailOcc.value
  void openEdit()
}

async function openCreate(
  defaults?: Partial<EventEditorDraft>,
  lockTimes = false,
  lockedLabel = '',
): Promise<void> {
  if (readOnly.value) return
  if (collections.value.length === 0) {
    toasts.error(t('app.calendar.noWritable'))
    return
  }
  if (!(await confirmLeave())) return
  createKindOpen.value = false
  pendingCreateRange.value = null
  closeTaskPanel()
  clearEventHighlight()
  detailOpen.value = false
  historyOpen.value = false
  detailOcc.value = null
  replaceQuery(view.value, date.value, null)
  editorMode.value = 'create'
  editorResourceId.value = null
  previewOcc.value = null
  const initial = defaults ?? defaultCreateTimes()
  editorDefaults.value =
    projectId.value && collectionsById.value.get(initial.calendarId ?? 0)?.writable
      ? { ...initial, projectId: projectId.value }
      : initial
  // 拖选/点新建都允许改时间；lockTimes 仅保留兼容（本批默认 false）。
  editorLockTimes.value = lockTimes
  editorLockedTimeLabel.value = lockTimes ? lockedLabel : ''
  conflictDraft.value = null
  editorOpen.value = true
  const draft = editorDefaults.value
  await nextTick()
  if (draft.start && draft.end) {
    syncEngineSelectFromDraft({
      start: draft.start,
      end: draft.end,
      allDay: draft.allDay ?? false,
      tzid: draft.tzid ?? timeZone.value,
    })
  }
}

function defaultCreateTimes(): Partial<EventEditorDraft> {
  const times = snappedCreateTimes(date.value, timeZone.value)
  return {
    allDay: false,
    start: times.start,
    end: times.end,
    tzid: timeZone.value,
    calendarId: defaultCreateCalendarId(),
  }
}

async function openEdit(): Promise<void> {
  const occ = previewOcc.value ?? detailOcc.value
  if (!occ || !canOccOverlayEdit(occ)) return
  if (!(await confirmLeave())) return
  closeTaskPanel()
  editorMode.value = 'edit'
  editorResourceId.value = occ.id
  editorLockTimes.value = false
  editorLockedTimeLabel.value = ''
  conflictDraft.value = null
  detailOpen.value = false
  historyOpen.value = false
  editorOpen.value = true
}

const eventsPending = computed(() => eventsQuery.isPending.value)
const eventsRefreshing = computed(() => isPlaceholderRefreshing(eventsQuery))
const eventsError = computed(() => eventsQuery.isError.value)
const eventsErrorMessage = computed(() =>
  eventsQuery.error.value instanceof Error
    ? eventsQuery.error.value.message
    : t('common.error.generic'),
)
const eventsHasData = computed(() => eventsQuery.data.value != null)

function handleConflict(draft: EventEditorDraft): void {
  conflictDraft.value = draft
  editorOpen.value = true
  const resourceId = editorResourceId.value
  void (async () => {
    if (resourceId !== null) {
      await queryClient.invalidateQueries({
        queryKey: queryKeys.events.detail(resourceId),
      })
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    await nextTick()
    editorRef.value?.reloadFromServer()
  })()
}

async function showCreatedEvent(id: number | string): Promise<void> {
  const urlId = typeof id === 'number' ? id : null
  try {
    const event = await fetchEvent(id)
    const occ = eventToOccurrence(event)
    const eventDate = event.dtstart ? isoToDateInput(event.dtstart, timeZone.value) : date.value
    date.value = eventDate
    detailOcc.value = occ
    previewOcc.value = occ
    highlightedOccurrenceId.value = occurrenceEventId(occ)
    pendingCreatedEvent.value = urlId !== null
    pendingEventId.value = urlId
    detailOpen.value = true
    // 创建后的定位只在本页内部使用，不写临时 id 导航以免关闭时反向打开详情。
    replaceQuery(view.value, eventDate, null)
  } catch {
    pendingCreatedEvent.value = urlId !== null
    pendingEventId.value = urlId
    detailOpen.value = true
  }
}

function closeDetails(): void {
  // 用户已关闭详情，延迟完成的实例查询不能再执行旧的深链定位。
  pendingEventId.value = null
  pendingCreatedEvent.value = false
  detailOpen.value = false
  detailOcc.value = null
  replaceQuery(view.value, date.value, null)
}

/** 关整栏：编辑、详情、历史、待办一起清，不要留下 detailOcc 撑空壳。 */
function closeEntirePanel(): void {
  editorOpen.value = false
  historyOpen.value = false
  closeTaskPanel()
  closeDetails()
  engineRef.value?.unselect()
}

async function onPanelOpenChange(next: boolean): Promise<void> {
  if (next) return
  if (!(await confirmLeave())) return
  closeEntirePanel()
}

async function onEditorSave(payload: EditorSavePayload): Promise<boolean> {
  if (editorSaving.value) return false
  editorSaving.value = true
  try {
    if (payload.mode === 'create') {
      const created = await createEvent(payload.body as Parameters<typeof createEvent>[0])
      toasts.success(t('app.calendar.created'))
      await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
      editorOpen.value = false
      await showCreatedEvent(created.id)
      return true
    }
    if (payload.resourceId === null || !payload.etag) return false
    const write = await patchEvent(
      payload.resourceId,
      payload.body as Parameters<typeof patchEvent>[1],
      payload.etag,
    )
    const nextEtag = isRecurrenceSplit(write) ? write.original.etag : write.etag
    toasts.success(t('app.calendar.saved'))
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
      queryClient.invalidateQueries({
        queryKey: queryKeys.events.detail(payload.resourceId),
      }),
    ])
    editorOpen.value = false
    detailOpen.value = true
    if (detailOcc.value?.id === payload.resourceId) {
      detailOcc.value = {
        ...detailOcc.value,
        summary: payload.draft.summary,
        location: payload.draft.location || null,
        tags: [...payload.draft.tags],
        status: payload.draft.status,
        etag: nextEtag,
      }
    } else if (previewOcc.value?.id === payload.resourceId) {
      detailOcc.value = {
        ...previewOcc.value,
        summary: payload.draft.summary,
        location: payload.draft.location || null,
        tags: [...payload.draft.tags],
        status: payload.draft.status,
        etag: nextEtag,
      }
    } else {
      try {
        const event = await fetchEvent(payload.resourceId)
        detailOcc.value = eventToOccurrence(event)
      } catch {
        /* keep current occurrence */
      }
    }
    return true
  } catch (error) {
    if (isApiError(error) && error.isConflict) {
      handleConflict(payload.draft)
      return false
    }
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
    return false
  } finally {
    editorSaving.value = false
  }
}

async function applyTimeChange(change: CalendarEventChange): Promise<void> {
  if (parseTaskCalendarEventId(change.id) || parseTimeCalendarEventId(change.id)) {
    change.revert()
    return
  }
  const occ = occurrenceByEventId(change.id)
  if (!occ || occ.overlay_hidden || !canOccOverlayEdit(occ)) {
    change.revert()
    return
  }
  const scopeResult = await promptRecurrenceScopeIfNeeded(occ.is_recurring)
  if (scopeResult === null) {
    change.revert()
    return
  }
  const scope = scopeResult === 'not-recurring' ? 'all' : scopeResult
  const times = fcRangeToTimeFields(change.start, change.end, change.allDay, timeZone.value)
  const previous = timeFieldsFromOccurrence(occ, collectionOf(occ), timeZone.value)
  const etag = occ.etag
  if (!etag) {
    change.revert()
    return
  }
  const recurrenceId = scope === 'all' ? null : occ.recurrence_id
  try {
    const write = await patchEvent(
      occ.id,
      {
        ...times,
        scope,
        recurrence_id: recurrenceId,
      },
      etag,
    )
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    const undo = undoTargetFromWrite(write, occ.id, scope, recurrenceId)
    toasts.undo(t('app.calendar.moved'), {
      label: t('common.action.undo'),
      onClick: () => {
        void patchEvent(
          undo.id,
          {
            ...previous,
            scope: undo.scope,
            recurrence_id: undo.recurrenceId,
          },
          undo.etag,
        )
          .then(() => queryClient.invalidateQueries({ queryKey: queryKeys.events.all }))
          .catch((error) => {
            toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
          })
      },
    })
  } catch (error) {
    change.revert()
    if (isApiError(error) && error.isConflict) {
      void queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
      return
    }
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

async function onDelete(): Promise<void> {
  const occ = previewOcc.value ?? detailOcc.value
  if (!occ || !canOccOverlayEdit(occ) || !occ.etag) return
  const scopeResult = await promptRecurrenceScopeIfNeeded(occ.is_recurring)
  if (scopeResult === null) return
  const scope = scopeResult === 'not-recurring' ? 'all' : scopeResult
  const overlayAdd = occ.overlay === 'add'
  const overlayHide = isOccReadonly(occ) && !overlayAdd
  try {
    await deleteEvent(occ.id, occ.etag, {
      scope,
      recurrenceId: scope === 'all' ? null : occ.recurrence_id,
    })
    closeEntirePanel()
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    if (overlayAdd) {
      toasts.success(t('app.calendar.overlayCleared'))
    } else if (overlayHide) {
      toasts.success(t('app.calendar.overlayHidden'))
    } else if (scope === 'all') {
      const id = occ.id
      toasts.undo(t('app.calendar.deleted'), {
        label: t('common.action.undo'),
        onClick: () => {
          void restoreDeletedEvent(id).then(() =>
            queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
          )
        },
      })
    } else {
      toasts.success(t('app.calendar.deletedThis'))
    }
  } catch (error) {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

function openInDay(): void {
  const occ = previewOcc.value ?? detailOcc.value
  if (!occ) return
  const day = eventDayKey(occ.instance_start, occ.is_all_day, timeZone.value)
  date.value = day
  setView('day')
}

function viewSource(): void {
  const occ = previewOcc.value
  if (!occ) return
  filter.setVisible(occ.collection_id, true)
  openInDay()
}

function viewSourceAndCloseContext(): void {
  viewSource()
  contextOpen.value = false
}

function openCopy(): void {
  copyTarget.value = defaultWritableCalendarId()
  copyOpen.value = true
}

function openCopyAndCloseContext(): void {
  openCopy()
  contextOpen.value = false
}

async function confirmCopy(): Promise<void> {
  const occ = previewOcc.value ?? detailOcc.value
  const to = copyTarget.value
  if (!occ || to === null) return
  if (!(await confirmLeave())) return
  try {
    const write = await copyEvent(occ.id, to)
    toasts.success(t('app.calendar.copied'))
    copyOpen.value = false
    filter.setVisible(to, true)
    previewOcc.value = null
    detailOcc.value = null
    detailOpen.value = false
    historyOpen.value = false
    editorMode.value = 'edit'
    editorResourceId.value = write.id
    editorLockTimes.value = false
    editorLockedTimeLabel.value = ''
    conflictDraft.value = null
    editorOpen.value = true
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
  } catch (error) {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

async function openHistory(): Promise<void> {
  if (!(await confirmLeave())) return
  const occ = previewOcc.value ?? detailOcc.value
  if (occ) editorResourceId.value = occ.id
  closeEntirePanel()
  historyOpen.value = true
}

watch(editorOpen, (open, wasOpen) => {
  if (wasOpen && !open) {
    engineRef.value?.unselect()
    requestAnimationFrame(() => lastEventEl.value?.focus())
  }
})

watch(taskPanelOpen, (open, wasOpen) => {
  if (wasOpen && !open) {
    taskCreateDefaults.value = null
    if (!editorOpen.value) engineRef.value?.unselect()
  }
})

const emptyDescription = computed(() => {
  if (collectionsAllHidden.value) return t('app.calendar.empty.filtered')
  if (view.value === 'month') return t('app.calendar.empty.month')
  if (view.value === 'day') return t('app.calendar.empty.day')
  if (view.value === 'agenda') return t('app.calendar.empty.agenda')
  return t('app.calendar.empty.week')
})

const showEmpty = computed(
  () =>
    !eventsQuery.isPending.value &&
    !eventsQuery.isError.value &&
    !(ui.calendarShowTimeRecords && recordsQuery.isError.value) &&
    !(ui.calendarShowTasks && tasksQuery.isPending.value && tasksQuery.data.value == null) &&
    !(
      ui.calendarShowTimeRecords &&
      recordsQuery.isPending.value &&
      recordsQuery.data.value == null
    ) &&
    calendarEvents.value.length === 0,
)
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 flex-col">
    <ContentToolbar class="h-auto min-h-(--toolbar-height) overflow-visible px-2 py-2">
      <EventQuickFilters
        :key="auth.user?.id"
        v-model:management-open="hiddenManagerOpen"
        :project-id="projectId"
        :calendar-ids="selectedCalendars"
        :tags="selectedTags"
        :q="selectedQuery"
        :priorities="selectedPriorities"
        :show-hidden="showHidden"
        :show-tasks="ui.calendarShowTasks"
        :show-time-records="ui.calendarShowTimeRecords"
        @apply="applyCalendarFilters"
      >
        <CalendarToolbar
          class="min-w-0 flex-1"
          :controller="engineRef?.controller"
          :view="view"
          :date="date"
          :week-start="weekStart"
          :labels="toolbarLabels"
          :show-zoom="timeGridZoom"
          :can-zoom-in="engineRef?.canZoomIn === true"
          :can-zoom-out="engineRef?.canZoomOut === true"
          @change-view="setView"
          @update:date="onDateJump"
          @today="onToday"
          @prev="onPrev"
          @next="onNext"
          @zoom-in="engineRef?.zoomIn()"
          @zoom-out="engineRef?.zoomOut()"
        />
      </EventQuickFilters>
    </ContentToolbar>
    <div class="relative flex min-h-0 flex-1">
      <div class="relative min-h-0 min-w-0 flex-1">
        <RefreshingFrame class="h-full min-h-0" :refreshing="eventsRefreshing">
          <CalendarEngine
            ref="engineRef"
            v-model:view="view"
            v-model:date="date"
            :events="calendarEvents"
            :time-zone="timeZone"
            :week-start="weekStart"
            :overlap-mode="calendarOverlapMode"
            :snap-minutes="ui.calendarSnapMinutes"
            :tag-limit="ui.calendarTagLimit"
            :editable="!readOnly && collections.length > 0"
            :selectable="!readOnly"
            :locale="fcLocale"
            @dates-set="onDatesSet"
            @select="onSelect"
            @event-click="onEventClick"
            @event-contextmenu="onEventContextMenu"
            @event-drop="applyTimeChange"
            @event-resize="applyTimeChange"
          />
        </RefreshingFrame>

        <div
          v-if="eventsPending && !eventsHasData"
          class="absolute inset-0 grid grid-cols-7 grid-rows-6 gap-px p-2"
          aria-busy="true"
          :aria-label="t('common.loading')"
        >
          <div v-for="cell in 42" :key="cell" class="bg-surface-sunken rounded-sm" />
        </div>
        <div
          v-if="eventsError && eventsHasData"
          class="bg-surface-sunken absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-2 px-3 py-2"
          role="alert"
        >
          <p class="text-danger text-sm">{{ eventsErrorMessage }}</p>
          <Button type="button" variant="outline" size="sm" @click="eventsQuery.refetch()">
            {{ t('common.action.retry') }}
          </Button>
        </div>
        <ErrorState
          v-else-if="eventsError"
          class="absolute inset-0"
          :message="eventsErrorMessage"
          @retry="eventsQuery.refetch()"
        />
        <div
          v-if="ui.calendarShowTimeRecords && recordsQuery.isError.value && !eventsError"
          class="bg-surface absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-2 border-b px-3 py-2 text-sm"
          role="alert"
        >
          {{ t('app.calendar.timeLoadFailed') }}
          <Button type="button" variant="outline" size="sm" @click="recordsQuery.refetch()">
            {{ t('common.action.retry') }}
          </Button>
        </div>
        <EmptyState
          v-if="showEmpty"
          class="pointer-events-none absolute inset-0 [&_button]:pointer-events-auto"
          :icon="CalendarDays"
          :description="emptyDescription"
          :action-label="t('app.calendar.empty.action')"
          kbd="c"
          @action="openCreate()"
        />
      </div>

      <ResponsiveDetailPanel
        :open="editorOpen || detailOpen"
        :split="useSplitDetail"
        :aria-label="
          editorOpen
            ? editorMode === 'create'
              ? t('app.calendar.editor.createTitle')
              : t('app.calendar.editor.editTitle')
            : t('app.calendar.details.title')
        "
        @update:open="onPanelOpenChange"
      >
        <EventEditor
          v-if="editorOpen"
          ref="editorRef"
          v-model:open="editorOpen"
          :mode="editorMode"
          :resource-id="editorResourceId"
          :occurrence="previewOcc ?? detailOcc"
          :collections="collections"
          :time-zone="timeZone"
          :defaults="editorDefaults"
          :lock-times="editorLockTimes"
          :locked-time-label="editorLockedTimeLabel"
          :conflict-draft="conflictDraft"
          :submitting="editorSaving"
          :persist="onEditorSave"
          @dismiss="closeEntirePanel"
          @history="openHistory"
          @draft-change="onCreateDraftChange"
        />
        <template v-else-if="detailOcc">
          <div class="flex h-full min-h-0 flex-col" data-testid="event-details">
            <DrawerHeader class="flex-row items-center">
              <h2 class="text-foreground font-semibold">{{ t('app.calendar.details.title') }}</h2>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                class="ml-auto"
                @click="closeEntirePanel"
              >
                {{ t('common.action.close') }}
              </Button>
            </DrawerHeader>
            <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
              <EventDetails
                :occurrence="detailOcc"
                :collection="collectionOf(detailOcc)"
                :time-zone="timeZone"
                :related-events="relatedCalendarItems.events"
                :related-tasks="relatedCalendarItems.tasks"
                @edit="editFromDetails"
                @delete="onDelete"
                @copy="openCopy"
                @history="openHistory"
                @overlay-cleared="closeEntirePanel"
                @related-event="onRelatedEventClick"
                @related-task="onRelatedTaskClick"
              />
            </div>
          </div>
        </template>
      </ResponsiveDetailPanel>
      <TaskEditPanel
        ref="taskPanelRef"
        v-model:open="taskPanelOpen"
        :task-id="selectedTask?.id ?? createdTaskId"
        :occurrence="selectedTask"
        :recurrence-id="selectedTask?.recurrence_id ?? null"
        :writable="selectedTaskWritable"
        :create-defaults="taskCreateDefaults"
        intent="detail"
        :split="useSplitDetail"
        @created="onTaskCreated"
        @toggle-complete="onTaskToggle"
      />
    </div>

    <CreateKindMenu
      v-model:open="createKindOpen"
      :x="createKindPos.x"
      :y="createKindPos.y"
      @event="() => void onCreateKindEvent()"
      @task="() => void onCreateKindTask()"
      @dismiss="onCreateKindDismiss"
    />

    <ItemContextMenu
      v-model:open="contextOpen"
      :x="contextPos.x"
      :y="contextPos.y"
      :can-edit="canOccOverlayEdit(previewOcc)"
      :can-delete="canOccOverlayEdit(previewOcc)"
      has-history
      @details="previewOcc && openOccurrenceDetails(previewOcc)"
      @edit="openEdit"
      @delete="onDelete"
      @history="openHistory"
    >
      <template #extra>
        <button
          v-if="isOccReadonly(previewOcc)"
          type="button"
          class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
          @click="viewSourceAndCloseContext"
        >
          {{ t('app.calendar.preview.viewSource') }}
        </button>
        <button
          type="button"
          class="hover:bg-accent flex w-full rounded-sm px-2 py-1.5 text-left text-sm"
          @click="openCopyAndCloseContext"
        >
          {{ t('app.calendar.preview.copy') }}
        </button>
      </template>
    </ItemContextMenu>

    <!-- 必须叠在事件编辑器之后，否则同层 z-overlay 会挡住范围框 -->
    <RecurrenceScopeDialog />
    <TaskRecurrenceScopeDialog />

    <HistoryDrawer
      v-model:open="historyOpen"
      kind="event"
      :resource-id="editorResourceId ?? detailOcc?.id ?? previewOcc?.id ?? 0"
      @restored="queryClient.invalidateQueries({ queryKey: queryKeys.events.all })"
    />

    <Dialog :open="!!openedRecord" @update:open="!$event && (openedRecordId = null)">
      <DialogContent
        v-if="openedRecord"
        class="z-overlay"
        @close-auto-focus.prevent="lastEventEl?.focus()"
      >
        <DialogHeader class="min-w-0 text-left">
          <DialogTitle class="wrap-anywhere">{{
            openedRecord.description || openedRecord.linked_summary || t('app.calendar.timeRecord')
          }}</DialogTitle>
          <DialogDescription
            >{{ t('app.calendar.timeRecord') }} ·
            {{
              formatCalendarRange(
                openedRecord.started_at,
                openedRecord.ended_at,
                false,
                timeZone,
                locale,
              )
            }}<span v-if="!openedRecord.ended_at">
              - {{ t('app.time.running') }}</span
            ></DialogDescription
          >
        </DialogHeader>
        <p
          v-if="
            openedRecord.linked_summary && openedRecord.linked_summary !== openedRecord.description
          "
          class="wrap-anywhere text-sm"
        >
          {{ openedRecord.linked_summary }}
        </p>
      </DialogContent>
    </Dialog>
    <Dialog v-model:open="copyOpen">
      <DialogContent class="z-overlay">
        <DialogHeader>
          <DialogTitle>{{ t('app.calendar.copy.title') }}</DialogTitle>
          <DialogDescription>{{ t('app.calendar.copy.description') }}</DialogDescription>
        </DialogHeader>
        <p v-if="copySourceCollection" class="text-sm" data-testid="copy-source">
          <span class="text-content-muted">{{ t('app.calendar.copy.source') }}</span>
          {{ copySourceCollection.name }}
        </p>
        <CollectionPicker
          v-if="writableCalendars.length > 0"
          v-model="copyTarget"
          kind="calendar"
          mode="write"
          :collections="writableCalendars"
        />
        <p v-else class="text-content-muted text-sm">{{ t('app.calendar.copy.empty') }}</p>
        <DialogFooter>
          <Button type="button" variant="outline" @click="copyOpen = false">
            {{ t('common.action.cancel') }}
          </Button>
          <Button
            type="button"
            data-testid="copy-confirm"
            :disabled="copyTarget === null"
            @click="confirmCopy"
          >
            {{ t('app.calendar.copy.confirm') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
