<script setup lang="ts">
import type {
  CalendarOptions,
  DateSelectInfo,
  DatesSetInfo,
  DayCellInfo,
  DayHeaderInfo,
  DayLaneInfo,
  EventClickInfo,
  EventDisplayInfo,
  EventDropInfo,
  EventInput,
  EventResizeDoneInfo,
  MountInfo,
} from '@fullcalendar/vue3'
import FullCalendar, { useCalendarController } from '@fullcalendar/vue3'
import dayGridPlugin from '@fullcalendar/vue3/daygrid'
import interactionPlugin from '@fullcalendar/vue3/interaction'
import listPlugin from '@fullcalendar/vue3/list'
import zhCnLocale from '@fullcalendar/vue3/locales/zh-cn'
import classicTheme from '@fullcalendar/vue3/themes/classic'
import timeGridPlugin from '@fullcalendar/vue3/timegrid'
import { useMutationObserver, useMediaQuery } from '@vueuse/core'
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { useTagColors } from '@/composables/useTagColors'
import { weekStartToFirstDay } from '@/lib/datetime'
import { normalizeTagName, visibleTagColors } from '@/lib/tags'
import { cn } from '@/lib/utils'

import CalendarEventBar from './CalendarEventBar.vue'
import { formatYmdInZone, resolveUrlDateFromDatesSet, todayInZone } from './date'
import { clampEventColor, fallbackEventColor, type ColorScheme } from './eventColor'
import { isTimedEventLive } from './occurrence'
import {
  canZoomIn as zoomCanIn,
  canZoomOut as zoomCanOut,
  clampZoomIndex,
  defaultZoomIndex,
  expandRowsForZoom,
  zoomLevelAt,
} from './timeZoom'
import type {
  CalendarDatesSet,
  CalendarEvent,
  CalendarEventChange,
  CalendarEventClick,
  CalendarSelectRange,
  CalendarViewName,
} from './types'
import { fromFcView, toFcView } from './views'

import '@fullcalendar/vue3/skeleton.css'
import '@fullcalendar/vue3/themes/classic/theme.css'
import '@/styles/fullcalendar-theme.css'

const PLUGINS = [classicTheme, dayGridPlugin, timeGridPlugin, listPlugin, interactionPlugin]

const props = withDefaults(
  defineProps<{
    events?: CalendarEvent[]
    timeZone: string
    view?: CalendarViewName
    date?: string
    weekStart?: number
    editable?: boolean
    selectable?: boolean
    locale?: string
  }>(),
  {
    events: () => [],
    view: 'week',
    weekStart: 1,
    editable: true,
    selectable: true,
    locale: 'zh-cn',
  },
)

const emit = defineEmits<{
  'event-drop': [change: CalendarEventChange]
  'event-resize': [change: CalendarEventChange]
  'event-click': [click: CalendarEventClick]
  'event-contextmenu': [click: CalendarEventClick]
  select: [range: CalendarSelectRange]
  'dates-set': [info: CalendarDatesSet]
  'update:view': [view: CalendarViewName]
  'update:date': [date: string]
}>()

const { t } = useI18n()
const controller = useCalendarController()
const rootEl = ref<HTMLElement | null>(null)
const fcRef = ref<{
  getApi: () => {
    unselect: () => void
    updateSize: () => void
    select: (start: Date | string, end?: Date | string) => void
    scrollToTime?: (time: string) => void
  }
} | null>(null)
const isDark = ref(document.documentElement.classList.contains('dark'))
const isNarrow = useMediaQuery('(max-width: 767px)')
const zoomIndex = ref(defaultZoomIndex(isNarrow.value))
const zoomLevel = computed(() => zoomLevelAt(zoomIndex.value))
const defaultZoom = computed(() => defaultZoomIndex(isNarrow.value))
const canZoomIn = computed(() => zoomCanIn(zoomIndex.value))
const canZoomOut = computed(() => zoomCanOut(zoomIndex.value))
const timeGridZoom = computed(() => props.view === 'week' || props.view === 'day')
let lastView: CalendarViewName | undefined
let suppressDateEmit = false
let suppressSelectEmit = false

function holdDateEmit(): void {
  suppressDateEmit = true
  void nextTick(() => {
    void nextTick(() => {
      suppressDateEmit = false
    })
  })
}

useMutationObserver(
  document.documentElement,
  () => {
    isDark.value = document.documentElement.classList.contains('dark')
  },
  { attributes: true, attributeFilter: ['class'] },
)

const scheme = computed<ColorScheme>(() => (isDark.value ? 'dark' : 'light'))
const { colors: tagColors } = useTagColors()

const fcEvents = computed<EventInput[]>(() =>
  props.events.map((event) => {
    const color = event.color
      ? clampEventColor(event.color, scheme.value)
      : fallbackEventColor(event.calendarId ?? event.id, scheme.value)
    const readOnly = event.readOnly === true
    const isTask = event.kind === 'task'
    const isTime = event.kind === 'time'
    const timeLocked = isTask || isTime
    const tags = event.tags ?? []
    const overlay = event.overlay ?? 'none'
    const overlayHidden = event.overlayHidden === true
    return {
      id: event.id,
      title: event.title,
      start: event.start,
      end: event.end,
      allDay: event.allDay,
      color,
      startEditable: props.editable && !timeLocked,
      durationEditable: props.editable && !timeLocked,
      editable: props.editable && !timeLocked,
      extendedProps: {
        readOnly,
        kind: event.kind ?? 'event',
        overlay,
        overlayHidden,
        cancelled: event.cancelled === true,
        completed: event.completed === true,
        running: event.running === true,
        hasReminder: event.hasReminder === true,
        highlighted: event.highlighted === true,
        selected: event.selected === true,
        calendarColor: color,
        calendarName: event.calendarName,
        status: event.status ?? null,
        tags,
        tagColors: visibleTagColors(tags, tagColors.value),
        tagColorMap: Object.fromEntries(
          tags.map((name) => [name, tagColors.value.get(normalizeTagName(name)) ?? null]),
        ),
        location: event.location ?? null,
      },
    }
  }),
)

function toChange(info: EventDropInfo | EventResizeDoneInfo): CalendarEventChange {
  return {
    id: info.event.id,
    start: info.event.startStr,
    end: info.event.endStr || info.event.startStr,
    allDay: info.event.allDay,
    revert: info.revert,
  }
}

function onEventDrop(info: EventDropInfo): void {
  const kind = info.event.extendedProps.kind
  if (kind === 'task' || kind === 'time') {
    info.revert()
    return
  }
  emit('event-drop', toChange(info))
}

function onEventResize(info: EventResizeDoneInfo): void {
  const kind = info.event.extendedProps.kind
  if (kind === 'task' || kind === 'time') {
    info.revert()
    return
  }
  emit('event-resize', toChange(info))
}

function onEventClick(info: EventClickInfo): void {
  info.jsEvent.preventDefault()
  emit('event-click', { id: info.event.id, el: info.el, jsEvent: info.jsEvent })
}

function onSelect(info: DateSelectInfo): void {
  if (suppressSelectEmit) return
  emit('select', {
    start: info.startStr,
    end: info.endStr || info.startStr,
    allDay: info.allDay,
    jsEvent: info.jsEvent,
  })
}

function onDatesSet(info: DatesSetInfo): void {
  const view = fromFcView(info.view.type)
  const current = controller.getDate() ?? info.view.currentStart
  const nextDate = resolveUrlDateFromDatesSet({
    isInitial: lastView === undefined,
    previousView: lastView ?? view,
    nextView: view,
    urlDate: props.date ?? todayInZone(props.timeZone),
    fcDate: current,
    timeZone: props.timeZone,
  })
  lastView = view
  emit('dates-set', {
    view,
    date: nextDate,
    activeStart: info.startStr,
    activeEnd: info.endStr,
  })
  emit('update:view', view)
  if (suppressDateEmit) return
  if (nextDate !== props.date) emit('update:date', nextDate)
  void nextTick(() => scrollNearNowIfToday())
}

function eventClass(info: EventDisplayInfo): string {
  const cancelled = info.event.extendedProps.cancelled === true
  const completed = info.event.extendedProps.completed === true
  // ponytail: live 只在 FC 重绘时更新；跨过整场会议再刷的话给 calendarOptions 加分钟钟
  const live =
    !cancelled &&
    !completed &&
    isTimedEventLive(info.event.allDay, info.event.start, info.event.end, new Date())
  return cn(
    'meridian-event group',
    info.view.type.startsWith('dayGrid') && 'meridian-event-month',
    info.isSelected && 'meridian-event-selected',
    cancelled && 'meridian-event-cancelled',
    info.isPast && 'meridian-event-past',
    completed && 'meridian-event-completed',
    live && 'meridian-event-live',
    info.event.extendedProps.readOnly === true && 'meridian-event-readonly',
    (info.event.extendedProps.overlay === 'patch' || info.event.extendedProps.overlay === 'add') &&
      'meridian-event-overlay',
    info.event.extendedProps.overlayHidden === true && 'meridian-event-overlay-hidden',
    info.event.extendedProps.kind === 'task' && 'meridian-event-task',
    info.event.extendedProps.kind === 'time' && 'meridian-event-time-record',
    info.event.extendedProps.highlighted === true && 'meridian-event-highlighted',
    info.event.extendedProps.selected === true && 'meridian-event-current',
    info.isDragging && !info.isMirror && 'meridian-event-dragging',
    info.isMirror && 'meridian-event-mirror',
    info.isResizing && 'meridian-event-resizing',
  )
}

function onEventKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  ;(event.currentTarget as HTMLElement).click()
}

const contextListeners = new WeakMap<HTMLElement, (event: MouseEvent) => void>()

function onEventContextMenu(info: MountInfo<EventDisplayInfo>, event: MouseEvent): void {
  event.preventDefault()
  emit('event-contextmenu', { id: info.event.id, el: info.el, jsEvent: event })
}

function eventDidMount(info: MountInfo<EventDisplayInfo>): void {
  const color = String(info.event.extendedProps.calendarColor || info.color || '')
  if (color) info.el.style.setProperty('--meridian-event-color', color)
  info.el.setAttribute('role', 'button')
  info.el.setAttribute('tabindex', '0')
  const title = info.event.title || t('app.calendar.untitled')
  const tags = Array.isArray(info.event.extendedProps.tags)
    ? (info.event.extendedProps.tags as string[])
    : []
  info.el.setAttribute(
    'aria-label',
    tags.length ? `${title} ${tags.map((tag) => `#${tag}`).join(' ')}` : title,
  )
  if (info.event.extendedProps.highlighted === true) {
    info.el.setAttribute('aria-current', 'true')
  }
  const tag = info.el.tagName
  if (tag !== 'A' && tag !== 'BUTTON') {
    info.el.addEventListener('keydown', onEventKeydown)
  }
  const onContext = (event: MouseEvent) => onEventContextMenu(info, event)
  contextListeners.set(info.el, onContext)
  info.el.addEventListener('contextmenu', onContext)
}

function eventWillUnmount(info: MountInfo<EventDisplayInfo>): void {
  info.el.removeEventListener('keydown', onEventKeydown)
  const onContext = contextListeners.get(info.el)
  if (onContext) info.el.removeEventListener('contextmenu', onContext)
}

function weekendClass(info: { dow: number }): string {
  return info.dow === 0 || info.dow === 6 ? 'meridian-weekend' : ''
}

function applyView(view: CalendarViewName): void {
  holdDateEmit()
  const fcView = toFcView(view)
  if (controller.view && controller.view.type !== fcView) {
    controller.changeView(fcView)
  }
  if (props.date) controller.gotoDate(props.date)
  emit('update:view', view)
}

function nowScrollTime(timeZone: string, now = new Date()): string {
  const raw = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hour: '2-digit',
    hour12: false,
    hourCycle: 'h23',
  }).format(now)
  const hour = Number.parseInt(raw, 10)
  if (!Number.isFinite(hour)) return '08:00:00'
  return `${String(Math.max(0, hour - 1)).padStart(2, '0')}:00:00`
}

function scrollNearNowIfToday(): void {
  if (props.view !== 'week' && props.view !== 'day') return
  if (props.date !== todayInZone(props.timeZone)) return
  fcRef.value?.getApi().scrollToTime?.(nowScrollTime(props.timeZone))
}

function goToday(): void {
  holdDateEmit()
  const today = todayInZone(props.timeZone)
  emit('update:date', today)
  controller.today()
  controller.gotoDate(today)
  void nextTick(() => scrollNearNowIfToday())
}

function goPrev(): void {
  controller.prev()
}

function goNext(): void {
  controller.next()
}

function unselect(): void {
  fcRef.value?.getApi().unselect()
}

function selectRange(start: string, end: string, allDay: boolean): void {
  const api = fcRef.value?.getApi()
  if (!api) return
  suppressSelectEmit = true
  try {
    if (allDay) {
      api.select(start, end)
    } else {
      api.select(new Date(start), new Date(end))
    }
  } finally {
    suppressSelectEmit = false
  }
}

function updateSize(): void {
  fcRef.value?.getApi().updateSize()
}

function timeScroller(): HTMLElement | null {
  return rootEl.value?.querySelector<HTMLElement>('.fc-timegrid-body .fc-scroller') ?? null
}

function withPreservedTimeScroll(run: () => void): void {
  const scroller = timeScroller()
  const beforeTop = scroller?.scrollTop ?? 0
  const beforeMax = scroller ? scroller.scrollHeight - scroller.clientHeight : 0
  const ratio = beforeMax > 0 ? beforeTop / beforeMax : 0
  run()
  void nextTick(() => {
    updateSize()
    const next = timeScroller()
    if (!next) return
    const max = next.scrollHeight - next.clientHeight
    if (max > 0) next.scrollTop = ratio * max
  })
}

function applyZoomIndex(next: number): void {
  const resolved = clampZoomIndex(next)
  if (resolved === zoomIndex.value) return
  withPreservedTimeScroll(() => {
    zoomIndex.value = resolved
  })
}

function zoomIn(): void {
  if (!timeGridZoom.value || !canZoomIn.value) return
  applyZoomIndex(zoomIndex.value + 1)
}

function zoomOut(): void {
  if (!timeGridZoom.value || !canZoomOut.value) return
  applyZoomIndex(zoomIndex.value - 1)
}

function onTimeZoomWheel(event: WheelEvent): void {
  if (!event.ctrlKey && !event.metaKey) return
  if (!timeGridZoom.value) return
  event.preventDefault()
  if (event.deltaY < 0) zoomIn()
  else if (event.deltaY > 0) zoomOut()
}

onMounted(() => {
  rootEl.value?.addEventListener('wheel', onTimeZoomWheel, { passive: false })
})

onBeforeUnmount(() => {
  rootEl.value?.removeEventListener('wheel', onTimeZoomWheel)
})

watch(
  () => props.view,
  (view) => {
    const fcView = toFcView(view)
    if (controller.view && controller.view.type !== fcView) {
      applyView(view)
    }
  },
)

watch(
  () => props.date,
  (date) => {
    if (!date) return
    const current = controller.getDate()
    if (!current) return
    if (formatYmdInZone(current, props.timeZone) === date) return
    holdDateEmit()
    controller.gotoDate(date)
    void nextTick(() => scrollNearNowIfToday())
  },
)

watch(
  () => props.events.find((event) => event.highlighted)?.id ?? null,
  (id) => {
    if (!id) return
    void nextTick(() => {
      const node = document.querySelector('.meridian-event-highlighted')
      if (node instanceof HTMLElement) {
        node.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'auto' })
      }
    })
  },
)

const calendarOptions = computed<CalendarOptions>(() => ({
  controller,
  plugins: PLUGINS,
  locales: [zhCnLocale],
  locale: props.locale,
  headerToolbar: false,
  initialView: toFcView(props.view),
  initialDate: props.date,
  timeZone: props.timeZone,
  firstDay: weekStartToFirstDay(props.weekStart),
  events: fcEvents.value,
  editable: props.editable,
  selectable: props.selectable,
  unselectAuto: false,
  selectMirror: true,
  nowIndicator: true,
  allDaySlot: true,
  dayMaxEvents: true,
  expandRows: expandRowsForZoom(zoomIndex.value, defaultZoom.value),
  height: '100%',
  tableHeaderSticky: true,
  slotDuration: zoomLevel.value.slotDuration,
  slotLabelInterval: zoomLevel.value.slotLabelInterval,
  slotMinHeight: zoomLevel.value.slotMinHeight,
  snapDuration: '00:15:00',
  eventMinHeight: isNarrow.value ? 32 : 22,
  longPressDelay: 400,
  eventLongPressDelay: 400,
  selectLongPressDelay: 400,
  eventResizableFromStart: true,
  scrollTime:
    props.date === todayInZone(props.timeZone) ? nowScrollTime(props.timeZone) : '08:00:00',
  eventTimeFormat: { hour: '2-digit', minute: '2-digit', hour12: false },
  displayEventEnd: false,
  className: 'meridian-calendar',
  moreLinkClass: 'meridian-more-link',
  nowIndicatorLineClass: 'meridian-now-line',
  nowIndicatorDotClass: 'meridian-now-dot',
  slotHeaderClass: 'meridian-slot-label',
  dayLaneClass: (info: DayLaneInfo) => weekendClass(info),
  dayCellClass: (info: DayCellInfo) => weekendClass(info),
  dayHeaderClass: (info: DayHeaderInfo) => weekendClass(info),
  eventClass,
  eventDidMount,
  eventWillUnmount,
  eventDrop: onEventDrop,
  eventResize: onEventResize,
  eventClick: onEventClick,
  select: onSelect,
  datesSet: onDatesSet,
}))

defineExpose({
  controller,
  applyView,
  goToday,
  goPrev,
  goNext,
  unselect,
  selectRange,
  updateSize,
  zoomIn,
  zoomOut,
  zoomIndex,
  canZoomIn,
  canZoomOut,
})
</script>

<template>
  <div ref="rootEl" class="flex h-full min-h-0 flex-col" data-testid="calendar-engine">
    <slot
      name="toolbar"
      :controller="controller"
      :view="view"
      :apply-view="applyView"
      :go-today="goToday"
      :go-prev="goPrev"
      :go-next="goNext"
    />
    <div class="min-h-0 flex-1">
      <FullCalendar ref="fcRef" :options="calendarOptions">
        <template #eventContent="arg">
          <CalendarEventBar :arg="arg" :time-zone="timeZone" />
        </template>
        <template #dayHeaderContent="arg">
          <div class="flex flex-col items-center gap-1">
            <span class="text-content-muted text-xs">{{ arg.weekdayText }}</span>
            <span :class="arg.isToday ? 'meridian-today-num' : 'tabular-nums'">{{
              arg.dayNumberText
            }}</span>
          </div>
        </template>
        <template #dayCellTopContent="arg">
          <span :class="arg.isToday ? 'meridian-today-num' : 'tabular-nums'">{{
            arg.dayNumberText
          }}</span>
        </template>
      </FullCalendar>
    </div>
  </div>
</template>

<style>
/*
 * 搜索深链高亮。inset 影子避开 .meridian-event 的 overflow:hidden。
 * 只做透明度入场；位移/缩放由 main.css 的 prefers-reduced-motion 全局压掉。
 */
@keyframes meridian-event-highlight-in {
  from {
    opacity: 0.7;
  }
  to {
    opacity: 1;
  }
}

.meridian-event.meridian-event-highlighted {
  box-shadow: inset 0 0 0 2px var(--color-brand) !important;
  background-color: color-mix(in oklch, var(--meridian-event-color) 22%, transparent) !important;
  animation: meridian-event-highlight-in 180ms var(--ease-enter);
}
</style>
