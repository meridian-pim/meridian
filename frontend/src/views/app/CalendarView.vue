<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onMounted, ref, watch } from 'vue'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize, useMediaQuery } from '@vueuse/core'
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
  patchEvent,
  restoreDeletedEvent,
  type EventOccurrenceOut,
} from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import CalendarToolbar from '@/components/calendar/CalendarToolbar.vue'
import EventEditor from '@/components/calendar/EventEditor.vue'
import EventDetails from '@/components/calendar/EventDetails.vue'
import type { EditorSavePayload } from '@/components/calendar/EventEditor.vue'
import type { EventEditorDraft } from '@/components/calendar/eventForm'
import {
  eventTimePresetValueForDate,
  isYmdToday,
  type EventTimePreset,
} from '@/components/calendar/eventTimePresets'
import EventPreview from '@/components/calendar/EventPreview.vue'
import EventQuickAdd from '@/components/calendar/EventQuickAdd.vue'
import RecurrenceScopeDialog from '@/components/calendar/RecurrenceScopeDialog.vue'
import {
  calendarQuery,
  addDaysYmd,
  formatCivilDateLabel,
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
import { fcRangeToFormTimes, fcRangeToTimeFields } from '@/components/calendar/eventPatch'
import {
  dateTimeLocalToOffsetIso,
  formatEventWhen,
  isoToDateInput,
  snappedCreateTimes,
} from '@/components/calendar/eventTime'
import {
  occurrenceEventId,
  occurrenceToCalendarEvent,
  parseOccurrenceEventId,
  eventToOccurrence,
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
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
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
import { Popover, PopoverAnchor, PopoverContent } from '@/components/ui/popover'
import { useHotkeys } from '@/composables/useHotkeys'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { isPlaceholderRefreshing } from '@/lib/query'
import { normalizeTagName } from '@/lib/tags'

const CalendarEngine = defineAsyncComponent(() => loadCalendarEngine())

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const filter = useCalendarFilterStore()
const toasts = useToast()
const queryClient = useQueryClient()
const isMobile = useMediaQuery('(max-width: 767px)')
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)
const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const weekStart = computed(() => auth.user?.week_start ?? 1)

const parsed = parseCalendarQuery(route.query, timeZone.value)
const view = ref<CalendarViewName>(parsed.view)
const date = ref(parsed.date)
const pendingEventId = ref<number | null>(parsed.eventId)
const highlightedOccurrenceId = ref<string | null>(null)
const range = ref<{ start: string; end: string } | null>(null)

const engineRef = ref<{
  controller: CalendarToolbarController
  applyView: (view: CalendarViewName) => void
  goToday: () => void
  goPrev: () => void
  goNext: () => void
  unselect: () => void
  selectRange: (start: string, end: string, allDay: boolean) => void
  updateSize: () => void
} | null>(null)

const quickOpen = ref(false)
const quickTitle = ref('')
const quickTags = ref<string[]>([])
const quickTimePreset = ref<EventTimePreset | null>(null)
const quickRange = ref<CalendarSelectRange | null>(null)
const quickCalendarId = ref<number | null>(null)
const editorSaving = ref(false)
const previewOpen = ref(false)
const previewOcc = ref<EventOccurrenceOut | null>(null)
const detailOpen = ref(false)
const detailOcc = ref<EventOccurrenceOut | null>(null)
const anchor = ref({ x: 0, y: 0 })
const editorOpen = ref(false)
const editorMode = ref<'create' | 'edit'>('create')
const editorDefaults = ref<Partial<EventEditorDraft>>({})
const editorLockTimes = ref(false)
const editorLockedTimeLabel = ref('')
const editorResourceId = ref<number | null>(null)
const editorRef = ref<{
  requestClose: () => Promise<void>
  reloadFromServer: () => void
} | null>(null)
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

watch([() => editorOpen.value || detailOpen.value, useSplitDetail], () => {
  void nextTick(() => engineRef.value?.updateSize())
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

function defaultWritableCalendarId(): number | null {
  return firstVisibleWritableCalendarId(
    writableCalendars.value.map((item) => item.id),
    (id) => filter.isVisible(id),
  )
}

const quickRangeLabel = computed(() => {
  const selected = quickRange.value
  if (!selected) return ''
  return formatEventWhen(
    selected.start,
    selected.end || selected.start,
    selected.allDay,
    timeZone.value,
    locale.value,
  )
})

const quickAnchorYmd = computed(() => quickRange.value?.start.slice(0, 10) ?? '')
const quickAnchorIsToday = computed(() => isYmdToday(quickAnchorYmd.value, timeZone.value))
const quickNextDayLabel = computed(() => {
  const ymd = quickAnchorYmd.value
  if (!ymd) return ''
  return formatCivilDateLabel(addDaysYmd(ymd, 1), locale.value)
})

const eventsQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.events.list({
      start: range.value?.start ?? date.value,
      end: range.value?.end ?? date.value,
    }),
  ),
  queryFn: ({ signal }) => {
    const window = range.value
    if (!window) return Promise.resolve([] as EventOccurrenceOut[])
    return fetchEventOccurrences({ start: window.start, end: window.end }, signal)
  },
  enabled: computed(() => range.value !== null),
  placeholderData: keepPreviousData,
  refetchInterval: 60_000,
  refetchIntervalInBackground: false,
})

const occurrences = computed(() => eventsQuery.data.value ?? [])

const calendarEvents = computed(() =>
  occurrences.value
    .filter((occ) => filter.isVisible(occ.collection_id))
    .map((occ) =>
      occurrenceToCalendarEvent(occ, collectionsById.value.get(occ.collection_id), {
        highlighted: highlightedOccurrenceId.value === occurrenceEventId(occ),
      }),
    ),
)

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
  const hasNew = current.new != null
  const currentId = parseCalendarEventId(current.id)
  if (
    current.view === next.view &&
    current.date === next.date &&
    currentId === nextEventId &&
    !hasNew &&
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
      new: undefined,
      calendar: undefined,
    },
  })
}

function clearEventHighlight(): void {
  highlightedOccurrenceId.value = null
  pendingEventId.value = null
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
  previewOpen.value = false
  detailOpen.value = true
}

watch(
  () => route.query,
  (query) => {
    const next = parseCalendarQuery(query, timeZone.value)
    if (next.view !== view.value) view.value = next.view
    if (next.date !== date.value) date.value = next.date
    if (next.eventId != null) {
      if (query.date == null) {
        void resolveEventReference(next.eventId)
        return
      }
      pendingEventId.value = next.eventId
      highlightedOccurrenceId.value = null
    }
    if (query.new === '1' || query.new === 'true') {
      openCreate()
      void router.replace({ query: omitNewQuery(query) })
    }
  },
)

async function resolveEventReference(id: number): Promise<void> {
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
  replaceQuery(nextView, nextDate, pendingEventId.value)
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
  if (pendingEventId.value != null && route.query.date == null) {
    void resolveEventReference(pendingEventId.value)
  } else {
    replaceQuery(view.value, date.value, pendingEventId.value)
  }
  if (route.query.new === '1' || route.query.new === 'true') openCreate()
})

function onDatesSet(info: CalendarDatesSet): void {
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
  create: () => openCreate(),
  escape: () => {
    if (!(editorOpen.value || detailOpen.value)) return false
    onPanelOpenChange(false)
    return true
  },
})

function setAnchor(jsEvent: MouseEvent | null): void {
  if (jsEvent) {
    anchor.value = { x: jsEvent.clientX, y: jsEvent.clientY }
    return
  }
  anchor.value = { x: Math.round(window.innerWidth / 2), y: Math.round(window.innerHeight / 3) }
}

function onSelect(rangeInfo: CalendarSelectRange): void {
  if (writableCalendars.value.length === 0) {
    toasts.error(t('app.calendar.noWritable'))
    engineRef.value?.unselect()
    return
  }
  clearEventHighlight()
  setAnchor(rangeInfo.jsEvent)
  quickRange.value = rangeInfo
  quickTitle.value = ''
  quickTags.value = []
  quickTimePreset.value = null
  quickCalendarId.value = defaultWritableCalendarId()
  previewOpen.value = false
  if (detailOpen.value) closeDetails()
  quickOpen.value = true
}

function closeQuick(): void {
  quickOpen.value = false
  engineRef.value?.unselect()
}

function onQuickOpenChange(open: boolean): void {
  if (open) {
    quickOpen.value = true
    return
  }
  closeQuick()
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

function isOccReadonly(occ: EventOccurrenceOut | null): boolean {
  if (!occ) return true
  const collection = collectionOf(occ)
  return collection ? isReadonlyCollection(collection) : true
}

function calendarNavLocked(): boolean {
  return editorOpen.value || detailOpen.value || quickOpen.value
}

function onEventClick(click: CalendarEventClick): void {
  const occ = occurrenceByEventId(click.id)
  if (!occ) return
  lastEventEl.value = click.el
  setAnchor(click.jsEvent)
  if (detailOpen.value && detailOcc.value && occurrenceEventId(detailOcc.value) === click.id) return
  if (previewOpen.value && previewOcc.value && occurrenceEventId(previewOcc.value) === click.id) {
    return
  }
  clearEventHighlight()
  previewOcc.value = occ
  detailOpen.value = false
  quickOpen.value = false
  previewOpen.value = true
}

function openDetails(): void {
  if (!previewOcc.value) return
  detailOcc.value = previewOcc.value
  previewOpen.value = false
  detailOpen.value = true
}

function editFromDetails(): void {
  if (!detailOcc.value) return
  previewOcc.value = detailOcc.value
  openEdit()
}

function openCreate(defaults?: Partial<EventEditorDraft>, lockTimes = false): void {
  if (writableCalendars.value.length === 0) {
    toasts.error(t('app.calendar.noWritable'))
    return
  }
  clearEventHighlight()
  editorMode.value = 'create'
  editorResourceId.value = null
  previewOcc.value = null
  editorDefaults.value = defaults ?? defaultCreateTimes()
  editorLockTimes.value = lockTimes
  editorLockedTimeLabel.value = lockTimes ? quickRangeLabel.value : ''
  conflictDraft.value = null
  previewOpen.value = false
  quickOpen.value = false
  editorOpen.value = true
}

function defaultCreateTimes(): Partial<EventEditorDraft> {
  const times = snappedCreateTimes(date.value, timeZone.value)
  return {
    allDay: false,
    start: times.start,
    end: times.end,
    tzid: timeZone.value,
    calendarId: defaultWritableCalendarId(),
  }
}

function openEdit(): void {
  const occ = previewOcc.value ?? detailOcc.value
  if (!occ || isOccReadonly(occ)) return
  editorMode.value = 'edit'
  editorResourceId.value = occ.id
  editorLockTimes.value = false
  editorLockedTimeLabel.value = ''
  conflictDraft.value = null
  previewOpen.value = false
  editorOpen.value = true
}

function openFromQuickMore(): void {
  const selected = quickRange.value
  const title = quickTitle.value
  closeQuick()
  const times = selected
    ? fcRangeToFormTimes(selected.start, selected.end, selected.allDay)
    : { start: `${date.value}T09:00`, end: `${date.value}T10:00` }
  openCreate(
    {
      summary: title,
      tags: [...quickTags.value],
      allDay: selected?.allDay ?? false,
      start: times.start,
      end: times.end,
      tzid: timeZone.value,
      calendarId: quickCalendarId.value ?? defaultWritableCalendarId(),
    },
    true,
  )
}

function addQuickTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || quickTags.value.some((item) => normalizeTagName(item) === normalized)) return
  quickTags.value = [...quickTags.value, name]
}

function applyQuickTimePreset(preset: EventTimePreset): void {
  const selected = quickRange.value
  if (!selected) return
  const ymd = selected.start.slice(0, 10)
  if (!/^\d{4}-\d{2}-\d{2}$/.test(ymd)) return
  const value = eventTimePresetValueForDate(preset, ymd)
  const start = dateTimeLocalToOffsetIso(value.start, timeZone.value)
  const end = dateTimeLocalToOffsetIso(value.end, timeZone.value)
  quickTimePreset.value = preset
  quickRange.value = { ...selected, allDay: false, start, end }
  engineRef.value?.selectRange(start, end, false)
}

const createMutation = useMutation({
  mutationFn: createEvent,
  onSuccess: async () => {
    toasts.success(t('app.calendar.created'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    closeQuick()
    editorOpen.value = false
  },
  onError: (error) => {
    if (isApiError(error) && error.isConflict) return
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  },
})

const creating = computed(() => createMutation.isPending.value)
const eventsPending = computed(() => eventsQuery.isPending.value)
const eventsRefreshing = computed(() => isPlaceholderRefreshing(eventsQuery))
const eventsError = computed(() => eventsQuery.isError.value)
const eventsErrorMessage = computed(() =>
  eventsQuery.error.value instanceof Error
    ? eventsQuery.error.value.message
    : t('common.error.generic'),
)
const eventsHasData = computed(() => eventsQuery.data.value != null)

async function saveQuick(): Promise<void> {
  const selected = quickRange.value
  const summary = quickTitle.value.trim()
  const calendarId = quickCalendarId.value ?? defaultWritableCalendarId()
  if (!selected || !summary || calendarId == null || createMutation.isPending.value) return
  const times = fcRangeToTimeFields(selected.start, selected.end, selected.allDay, timeZone.value)
  try {
    await createMutation.mutateAsync({
      calendar_id: calendarId,
      summary,
      dtstart: times.dtstart ?? selected.start,
      dtend: times.dtend,
      time_type: times.time_type ?? (selected.allDay ? 'date' : 'zoned'),
      tzid: times.tzid,
      categories: quickTags.value,
    })
  } catch (error) {
    if (isApiError(error) && error.isConflict) {
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => {
          void queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
        },
      })
    }
  }
}

function handleConflict(draft: EventEditorDraft): void {
  conflictDraft.value = draft
  toasts.conflict(t('common.error.conflict'), {
    label: t('common.action.reload'),
    onClick: () => {
      editorOpen.value = true
      // 先用当前缓存填回，避免随后 refetch 时表单仍 dirty 再弹一次「其它设备已修改」。
      editorRef.value?.reloadFromServer()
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
    },
  })
}

async function showCreatedEvent(id: number): Promise<void> {
  try {
    const event = await fetchEvent(id)
    const occ = eventToOccurrence(event)
    const eventDate = event.dtstart ? isoToDateInput(event.dtstart, timeZone.value) : date.value
    date.value = eventDate
    detailOcc.value = occ
    previewOcc.value = occ
    highlightedOccurrenceId.value = occurrenceEventId(occ)
    pendingEventId.value = id
    detailOpen.value = true
    replaceQuery(view.value, eventDate, id)
  } catch {
    pendingEventId.value = id
    detailOpen.value = true
  }
}

function closeDetails(): void {
  detailOpen.value = false
  replaceQuery(view.value, date.value, null)
}

function onPanelOpenChange(next: boolean): void {
  if (next) return
  if (editorOpen.value) {
    void editorRef.value?.requestClose()
    return
  }
  closeDetails()
}

async function onEditorSave(payload: EditorSavePayload): Promise<void> {
  if (editorSaving.value) return
  editorSaving.value = true
  try {
    if (payload.mode === 'create') {
      const created = await createEvent(payload.body as Parameters<typeof createEvent>[0])
      toasts.success(t('app.calendar.created'))
      await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
      editorOpen.value = false
      await showCreatedEvent(created.id)
      return
    }
    if (payload.resourceId === null || !payload.etag) return
    await patchEvent(
      payload.resourceId,
      payload.body as Parameters<typeof patchEvent>[1],
      payload.etag,
    )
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
      }
    } else if (previewOcc.value?.id === payload.resourceId) {
      detailOcc.value = {
        ...previewOcc.value,
        summary: payload.draft.summary,
        location: payload.draft.location || null,
        tags: [...payload.draft.tags],
        status: payload.draft.status,
      }
    } else {
      try {
        const event = await fetchEvent(payload.resourceId)
        detailOcc.value = eventToOccurrence(event)
      } catch {
        /* keep current occurrence */
      }
    }
  } catch (error) {
    if (isApiError(error) && error.isConflict) {
      handleConflict(payload.draft)
      return
    }
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  } finally {
    editorSaving.value = false
  }
}

async function applyTimeChange(change: CalendarEventChange): Promise<void> {
  const occ = occurrenceByEventId(change.id)
  if (!occ || isOccReadonly(occ)) {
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
  const etag = occ.etag
  if (!etag) {
    change.revert()
    return
  }
  try {
    await patchEvent(
      occ.id,
      {
        ...times,
        scope,
        recurrence_id: scope === 'all' ? null : occ.recurrence_id,
      },
      etag,
    )
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    toasts.success(t('app.calendar.moved'))
  } catch (error) {
    change.revert()
    if (isApiError(error) && error.isConflict) {
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => {
          void queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
        },
      })
      return
    }
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

async function onDelete(): Promise<void> {
  const occ = previewOcc.value ?? detailOcc.value
  if (!occ || isOccReadonly(occ) || !occ.etag) return
  const scopeResult = await promptRecurrenceScopeIfNeeded(occ.is_recurring)
  if (scopeResult === null) return
  const scope = scopeResult === 'not-recurring' ? 'all' : scopeResult
  try {
    await deleteEvent(occ.id, occ.etag, {
      scope,
      recurrenceId: scope === 'all' ? null : occ.recurrence_id,
    })
    previewOpen.value = false
    closeDetails()
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
    if (scope === 'all') {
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
  const occ = previewOcc.value
  if (!occ) return
  const day = eventDayKey(occ.instance_start, occ.is_all_day, timeZone.value)
  previewOpen.value = false
  date.value = day
  setView('day')
}

function viewSource(): void {
  const occ = previewOcc.value
  if (!occ) return
  filter.setVisible(occ.collection_id, true)
  openInDay()
}

function openCopy(): void {
  const first = writableCalendars.value[0]
  copyTarget.value = first?.id ?? null
  copyOpen.value = true
}

async function confirmCopy(): Promise<void> {
  const occ = previewOcc.value ?? detailOcc.value
  const to = copyTarget.value
  if (!occ || to === null) return
  try {
    await copyEvent(occ.id, to)
    toasts.success(t('app.calendar.copied'))
    copyOpen.value = false
    previewOpen.value = false
    await queryClient.invalidateQueries({ queryKey: queryKeys.events.all })
  } catch (error) {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  }
}

function openHistory(): void {
  editorOpen.value = false
  historyOpen.value = true
}

function keepPreviewOnEventPointer(event: Event): void {
  const detail = 'detail' in event ? event.detail : undefined
  const original =
    detail && typeof detail === 'object' && 'originalEvent' in detail
      ? (detail as { originalEvent?: Event }).originalEvent
      : event
  const target = original?.target ?? event.target
  if (target instanceof Element && target.closest('.meridian-event')) event.preventDefault()
}

watch(editorOpen, (open, wasOpen) => {
  if (wasOpen && !open) {
    requestAnimationFrame(() => lastEventEl.value?.focus())
  }
})

const collectionsAllHidden = computed(
  () =>
    collections.value.length > 0 && collections.value.every((item) => !filter.isVisible(item.id)),
)

const emptyDescription = computed(() => {
  if (collectionsAllHidden.value) return t('app.calendar.empty.filtered')
  if (view.value === 'month') return t('app.calendar.empty.month')
  if (view.value === 'day') return t('app.calendar.empty.day')
  if (view.value === 'agenda') return t('app.calendar.empty.agenda')
  return t('app.calendar.empty.week')
})

const showEmpty = computed(
  () =>
    !eventsQuery.isPending.value && !eventsQuery.isError.value && calendarEvents.value.length === 0,
)
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 flex-col">
    <ContentToolbar class="px-2">
      <CalendarToolbar
        :controller="engineRef?.controller"
        :view="view"
        :labels="toolbarLabels"
        @change-view="setView"
        @today="onToday"
        @prev="onPrev"
        @next="onNext"
      />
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
            :editable="writableCalendars.length > 0"
            :selectable="true"
            :locale="fcLocale"
            @dates-set="onDatesSet"
            @select="onSelect"
            @event-click="onEventClick"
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
        <EmptyState
          v-if="showEmpty"
          class="absolute inset-0"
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
          @save="onEditorSave"
          @history="openHistory"
        />
        <template v-else-if="detailOcc">
          <div class="flex h-full min-h-0 flex-col">
            <DrawerHeader class="flex-row items-center">
              <h2 class="text-foreground font-semibold">{{ t('app.calendar.details.title') }}</h2>
              <Button type="button" variant="ghost" size="sm" class="ml-auto" @click="closeDetails">
                {{ t('common.action.close') }}
              </Button>
            </DrawerHeader>
            <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
              <EventDetails
                :occurrence="detailOcc"
                :collection="collectionOf(detailOcc)"
                :time-zone="timeZone"
                @edit="editFromDetails"
                @delete="onDelete"
                @copy="openCopy"
              />
            </div>
          </div>
        </template>
      </ResponsiveDetailPanel>
    </div>

    <Popover :open="quickOpen && !isMobile" @update:open="onQuickOpenChange">
      <PopoverAnchor as-child>
        <div
          class="pointer-events-none fixed size-0"
          :style="{ left: `${anchor.x}px`, top: `${anchor.y}px` }"
        />
      </PopoverAnchor>
      <PopoverContent class="w-80" align="start">
        <EventQuickAdd
          v-model="quickTitle"
          v-model:tags="quickTags"
          v-model:calendar-id="quickCalendarId"
          :submitting="creating"
          :active-time-preset="quickTimePreset"
          :range-label="quickRangeLabel"
          :anchor-is-today="quickAnchorIsToday"
          :next-day-label="quickNextDayLabel"
          :calendars="writableCalendars"
          @save="saveQuick"
          @more="openFromQuickMore"
          @tag="addQuickTag"
          @time-preset="applyQuickTimePreset"
        />
      </PopoverContent>
    </Popover>

    <Dialog :open="quickOpen && isMobile" @update:open="onQuickOpenChange">
      <DialogContent class="z-overlay sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{{ t('app.calendar.editor.createTitle') }}</DialogTitle>
          <DialogDescription class="sr-only">{{
            t('app.calendar.quickAdd.placeholder')
          }}</DialogDescription>
        </DialogHeader>
        <EventQuickAdd
          v-model="quickTitle"
          v-model:tags="quickTags"
          v-model:calendar-id="quickCalendarId"
          :submitting="creating"
          :active-time-preset="quickTimePreset"
          :range-label="quickRangeLabel"
          :anchor-is-today="quickAnchorIsToday"
          :next-day-label="quickNextDayLabel"
          :calendars="writableCalendars"
          @save="saveQuick"
          @more="openFromQuickMore"
          @tag="addQuickTag"
          @time-preset="applyQuickTimePreset"
        />
      </DialogContent>
    </Dialog>

    <Popover :open="previewOpen && !isMobile" @update:open="previewOpen = $event">
      <PopoverAnchor as-child>
        <div
          class="pointer-events-none fixed size-0"
          :style="{ left: `${anchor.x}px`, top: `${anchor.y}px` }"
        />
      </PopoverAnchor>
      <PopoverContent
        v-if="previewOcc"
        class="w-80"
        align="start"
        @pointer-down-outside="keepPreviewOnEventPointer"
      >
        <EventPreview
          :occurrence="previewOcc"
          :collection="collectionOf(previewOcc)"
          :time-zone="timeZone"
          @edit="openEdit"
          @delete="onDelete"
          @details="openDetails"
          @copy="openCopy"
          @view-source="viewSource"
        />
      </PopoverContent>
    </Popover>

    <Dialog :open="previewOpen && isMobile" @update:open="previewOpen = $event">
      <DialogContent class="z-overlay sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{{ previewOcc?.summary || t('app.calendar.untitled') }}</DialogTitle>
          <DialogDescription class="sr-only">{{ t('app.calendar.title') }}</DialogDescription>
        </DialogHeader>
        <EventPreview
          v-if="previewOcc"
          :occurrence="previewOcc"
          :collection="collectionOf(previewOcc)"
          :time-zone="timeZone"
          @edit="openEdit"
          @delete="onDelete"
          @details="openDetails"
          @copy="openCopy"
          @view-source="viewSource"
        />
      </DialogContent>
    </Dialog>

    <!-- 必须叠在事件编辑器之后，否则同层 z-overlay 会挡住范围框 -->
    <RecurrenceScopeDialog />

    <HistoryDrawer
      v-model:open="historyOpen"
      kind="event"
      :resource-id="editorResourceId ?? 0"
      @restored="queryClient.invalidateQueries({ queryKey: queryKeys.events.all })"
    />

    <Dialog v-model:open="copyOpen">
      <DialogContent class="z-overlay">
        <DialogHeader>
          <DialogTitle>{{ t('app.calendar.copy.title') }}</DialogTitle>
          <DialogDescription>{{ t('app.calendar.copy.description') }}</DialogDescription>
        </DialogHeader>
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
          <Button type="button" :disabled="copyTarget === null" @click="confirmCopy">
            {{ t('app.calendar.copy.confirm') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
