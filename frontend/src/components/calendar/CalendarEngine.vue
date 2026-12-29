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
import {
  useMutationObserver,
  useMediaQuery,
  usePreferredReducedMotion,
  useResizeObserver,
} from '@vueuse/core'
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { CalendarOverlapMode } from '@/api/types'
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
    overlapMode?: CalendarOverlapMode
    snapMinutes?: number
    tagLimit?: number | null
    editable?: boolean
    selectable?: boolean
    locale?: string
  }>(),
  {
    events: () => [],
    view: 'week',
    weekStart: 1,
    overlapMode: 'overlay',
    snapMinutes: 5,
    tagLimit: 2,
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
const reducedMotion = usePreferredReducedMotion()
const rootEl = ref<HTMLElement | null>(null)
const fcRef = ref<InstanceType<typeof FullCalendar> | null>(null)
const isDark = ref(document.documentElement.classList.contains('dark'))
const isNarrow = useMediaQuery('(max-width: 767px)')
const zoomIndex = ref(defaultZoomIndex(isNarrow.value))
const zoomLevel = computed(() => zoomLevelAt(zoomIndex.value))
const defaultZoom = computed(() => defaultZoomIndex(isNarrow.value))
const canZoomIn = computed(() => zoomCanIn(zoomIndex.value))
const canZoomOut = computed(() => zoomCanOut(zoomIndex.value))
const timeGridZoom = computed(() => props.view === 'week' || props.view === 'day')
let lastView: CalendarViewName | undefined
let lastActiveStart: number | undefined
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

/** FullCalendar 会把相同起止时刻扩成默认的一小时；给单点定时待办一个 1ms 区间保留真实锚点。 */
function fullCalendarEventEnd(event: CalendarEvent): string | undefined {
  if (event.kind !== 'task' || !event.taskTimeRole || event.allDay === true) return event.end
  const startTime = Date.parse(event.start)
  if (!Number.isFinite(startTime)) {
    throw new RangeError(`单点待办开始时间无效: ${event.start}`)
  }
  return new Date(startTime + 1).toISOString()
}

const fcEvents = computed<EventInput[]>(() =>
  props.events.map((event) => {
    const color = event.color
      ? clampEventColor(event.color, scheme.value)
      : event.kind === 'time'
        ? 'var(--color-brand)'
        : fallbackEventColor(event.calendarId ?? event.id, scheme.value)
    const readOnly = event.readOnly === true
    const isTask = event.kind === 'task'
    const isTime = event.kind === 'time'
    const timeLocked = isTask || isTime || event.overlayHidden === true
    const tags = event.tags ?? []
    const overlay = event.overlay ?? 'none'
    const overlayHidden = event.overlayHidden === true
    return {
      id: event.id,
      title: event.title,
      start: event.start,
      end: fullCalendarEventEnd(event),
      allDay: event.allDay,
      color,
      startEditable: props.editable && !timeLocked,
      durationEditable: props.editable && !timeLocked,
      editable: props.editable && !timeLocked,
      extendedProps: {
        readOnly,
        linkedTitle: event.linkedTitle,
        previewResourceId: event.previewResourceId,
        kind: event.kind ?? 'event',
        taskTimeRole: event.taskTimeRole,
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
    scheduleReadableOverlapLayout()
    return
  }
  emit('event-drop', toChange(info))
  scheduleReadableOverlapLayout()
}

function onEventResize(info: EventResizeDoneInfo): void {
  const kind = info.event.extendedProps.kind
  if (kind === 'task' || kind === 'time') {
    info.revert()
    scheduleReadableOverlapLayout()
    return
  }
  emit('event-resize', toChange(info))
  scheduleReadableOverlapLayout()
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
  if (
    lastActiveStart !== undefined &&
    lastView === view &&
    lastActiveStart !== info.start.getTime()
  ) {
    animateCalendarPage(info, lastActiveStart)
  }
  lastActiveStart = info.start.getTime()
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

function animateCalendarPage(info: DatesSetInfo, previousStart: number): void {
  if (
    document.documentElement.dataset.motionLevel === 'minimal' ||
    reducedMotion.value === 'reduce'
  ) {
    return
  }
  const viewHarness = rootEl.value?.querySelector<HTMLElement>('.fc-view-harness')
  if (!viewHarness || typeof viewHarness.animate !== 'function') return

  const styles = getComputedStyle(viewHarness)
  const duration = Number.parseFloat(styles.getPropertyValue('--duration-base'))
  const distance = Number.parseFloat(styles.getPropertyValue('--motion-distance'))
  const direction = info.start.getTime() > previousStart ? 1 : -1
  viewHarness.getAnimations().forEach((animation) => animation.cancel())
  viewHarness.animate(
    [
      { opacity: 0.84, transform: `translateX(${direction * distance}px)` },
      { opacity: 1, transform: 'translateX(0)' },
    ],
    {
      duration: Number.isFinite(duration) ? duration : 180,
      easing: 'cubic-bezier(0.2, 0, 0, 1)',
    },
  )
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
    (info.event.extendedProps.taskTimeRole === 'start' ||
      info.event.extendedProps.taskTimeRole === 'end') &&
      'meridian-event-point-task',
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
  event.stopPropagation()
  ;(event.currentTarget as HTMLElement).click()
}

const contextListeners = new WeakMap<HTMLElement, (event: MouseEvent) => void>()
const mountedTimeGridEvents = new Map<HTMLElement, MountInfo<EventDisplayInfo>>()
const overlapPositions = new WeakMap<HTMLElement, OverlapPositionRecord>()
let overlapLayoutFrame: number | null = null
let overlapLayoutUnmounting = false

interface HorizontalPosition {
  start: string
  end: string
  marginEnd: string
}

interface OverlapPositionRecord {
  original: HorizontalPosition
  applied: HorizontalPosition | null
}

interface MountedOverlapEvent {
  info: MountInfo<EventDisplayInfo>
  wrapper: HTMLElement
  title: HTMLElement
  start: number
  end: number
}

/** FullCalendar v7 没有单个重叠组的排布选项；在渲染后测量文字，再按时间组重排其定位包装层。 */
function readHorizontalPosition(element: HTMLElement): HorizontalPosition {
  return {
    start: element.style.insetInlineStart,
    end: element.style.insetInlineEnd,
    marginEnd: element.style.marginInlineEnd,
  }
}

function writeHorizontalPosition(element: HTMLElement, position: HorizontalPosition): void {
  element.style.insetInlineStart = position.start
  element.style.insetInlineEnd = position.end
  element.style.marginInlineEnd = position.marginEnd
}

function sameHorizontalPosition(left: HorizontalPosition, right: HorizontalPosition): boolean {
  return left.start === right.start && left.end === right.end && left.marginEnd === right.marginEnd
}

function restoreHorizontalPosition(element: HTMLElement): void {
  const current = readHorizontalPosition(element)
  const record = overlapPositions.get(element)
  if (!record) {
    overlapPositions.set(element, { original: current, applied: null })
    return
  }

  // FullCalendar may replace its native coordinates after a resize or event update.
  if (!record.applied || !sameHorizontalPosition(current, record.applied)) {
    record.original = current
  }
  writeHorizontalPosition(element, record.original)
  record.applied = null
}

function applyHorizontalPosition(element: HTMLElement, lane: number, laneCount: number): void {
  const record = overlapPositions.get(element)
  if (!record) return

  const position = {
    start: `${(lane / laneCount) * 100}%`,
    end: `${((laneCount - lane - 1) / laneCount) * 100}%`,
    marginEnd: '0px',
  }
  writeHorizontalPosition(element, position)
  record.applied = position
}

function stackingOrder(event: MountedOverlapEvent): number {
  return event.info.level + (event.info.isSelected ? 1000 : 0)
}

function hasVisibleTextOverlap(event: MountedOverlapEvent, group: MountedOverlapEvent[]): boolean {
  if (event.title.scrollWidth > event.title.clientWidth + 1) return true

  const titleRect = event.title.getBoundingClientRect()

  return group.some((other) => {
    if (other === event || stackingOrder(other) <= stackingOrder(event)) return false
    const otherRect = other.info.el.getBoundingClientRect()
    return (
      titleRect.left < otherRect.right &&
      titleRect.right > otherRect.left &&
      titleRect.top < otherRect.bottom &&
      titleRect.bottom > otherRect.top
    )
  })
}

function reflowReadableGroup(group: MountedOverlapEvent[]): void {
  if (group.length < 2) return
  // 计划与工时相交时，两边都要能点到。纯计划仍使用账号选定的重叠模式。
  const hasActual = group.some(({ info }) => info.event.extendedProps.kind === 'time')
  const mixed = hasActual && group.some(({ info }) => info.event.extendedProps.kind !== 'time')
  if (
    !mixed &&
    (props.overlapMode !== 'readable' ||
      !group.some((event) => hasVisibleTextOverlap(event, group)))
  )
    return

  const laneEnds: number[] = []
  const assignments: Array<{ event: MountedOverlapEvent; lane: number }> = []
  for (const event of group) {
    let lane = laneEnds.findIndex((end) => end <= event.start)
    if (lane === -1) {
      lane = laneEnds.length
      laneEnds.push(event.end)
    } else {
      laneEnds[lane] = event.end
    }
    assignments.push({ event, lane })
  }

  for (const assignment of assignments) {
    applyHorizontalPosition(assignment.event.wrapper, assignment.lane, laneEnds.length)
  }
}

function reflowReadableOverlapGroups(): void {
  const byColumn = new Map<HTMLElement, MountedOverlapEvent[]>()
  for (const info of mountedTimeGridEvents.values()) {
    const wrapper = info.el.parentElement
    restoreHorizontalPosition(wrapper ?? info.el)
    const start = info.event.start
    const end = info.event.end
    if (
      props.overlapMode === 'separate' ||
      info.isMirror ||
      info.event.allDay ||
      !info.view.type.startsWith('timeGrid') ||
      !start ||
      !end ||
      end.getTime() <= start.getTime() ||
      !wrapper
    ) {
      continue
    }

    const column = info.el.closest<HTMLElement>('[data-date]')
    const title = info.el.querySelector<HTMLElement>('[data-calendar-event-title]')
    if (!column || !title) continue

    const events = byColumn.get(column) ?? []
    events.push({
      info,
      wrapper,
      title,
      start: start.getTime(),
      end: end.getTime(),
    })
    byColumn.set(column, events)
  }

  for (const events of byColumn.values()) {
    events.sort((left, right) => left.start - right.start || left.end - right.end)
    let group: MountedOverlapEvent[] = []
    let groupEnd = Number.NEGATIVE_INFINITY

    for (const event of events) {
      if (group.length && event.start >= groupEnd) {
        reflowReadableGroup(group)
        group = []
        groupEnd = Number.NEGATIVE_INFINITY
      }
      group.push(event)
      groupEnd = Math.max(groupEnd, event.end)
    }
    reflowReadableGroup(group)
  }
}

function scheduleReadableOverlapLayout(): void {
  if (overlapLayoutUnmounting) return
  if (overlapLayoutFrame !== null) cancelAnimationFrame(overlapLayoutFrame)
  overlapLayoutFrame = requestAnimationFrame(() => {
    overlapLayoutFrame = null
    reflowReadableOverlapGroups()
  })
}

// FullCalendar 把横向定位放在 eventDidMount 暴露节点的父包装层，v7 没有对应的公开单组定位 API。
useResizeObserver(rootEl, scheduleReadableOverlapLayout)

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
  if (info.event.extendedProps.kind === 'time') {
    info.el.setAttribute('aria-description', t('app.calendar.timeRecord'))
  }
  const tag = info.el.tagName
  if (tag !== 'BUTTON') {
    info.el.addEventListener('keydown', onEventKeydown)
  }
  const onContext = (event: MouseEvent) => onEventContextMenu(info, event)
  contextListeners.set(info.el, onContext)
  info.el.addEventListener('contextmenu', onContext)
  mountedTimeGridEvents.set(info.el, info)
  scheduleReadableOverlapLayout()
}

function eventWillUnmount(info: MountInfo<EventDisplayInfo>): void {
  info.el.removeEventListener('keydown', onEventKeydown)
  const onContext = contextListeners.get(info.el)
  if (onContext) info.el.removeEventListener('contextmenu', onContext)
  mountedTimeGridEvents.delete(info.el)
  scheduleReadableOverlapLayout()
}

function weekendClass(info: { dow: number }): string {
  return info.dow === 0 || info.dow === 6 ? 'meridian-weekend' : ''
}

const overlapOptions = computed<Partial<Pick<CalendarOptions, 'slotEventOverlap'>>>(() => {
  if (props.overlapMode === 'separate') return { slotEventOverlap: false }
  // readable 保持原生叠加，再通过既有事件挂载路径只拆开文字受遮挡的重叠组。
  return { slotEventOverlap: true }
})

watch(() => props.overlapMode, scheduleReadableOverlapLayout, { flush: 'post' })
watch(fcEvents, scheduleReadableOverlapLayout, { flush: 'post' })
watch(zoomIndex, scheduleReadableOverlapLayout, { flush: 'post' })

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
  overlapLayoutUnmounting = true
  if (overlapLayoutFrame !== null) cancelAnimationFrame(overlapLayoutFrame)
  overlapLayoutFrame = null
  mountedTimeGridEvents.clear()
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
  allDayHeaderClass: 'meridian-all-day-header',
  dayCellInnerClass: 'meridian-day-cell-inner',
  dayMaxEvents: true,
  expandRows: expandRowsForZoom(zoomIndex.value, defaultZoom.value),
  height: '100%',
  tableHeaderSticky: true,
  slotDuration: zoomLevel.value.slotDuration,
  slotHeaderInterval: zoomLevel.value.slotLabelInterval,
  slotMinHeight: zoomLevel.value.slotMinHeight,
  snapDuration: `00:${String(props.snapMinutes).padStart(2, '0')}:00`,
  eventMinHeight: isNarrow.value ? 32 : 22,
  ...overlapOptions.value,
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
          <CalendarEventBar :arg="arg" :time-zone="timeZone" :tag-limit="tagLimit" />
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
  animation: meridian-event-highlight-in var(--duration-base) var(--ease-enter);
}
</style>
