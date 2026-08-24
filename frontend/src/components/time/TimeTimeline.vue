<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useNow } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import { fetchCalendars, isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventOccurrenceOut } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import type { TaskOccurrenceOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import { formatDragEdge } from '@/components/calendar/eventTime'
import TimeRecordBlock from '@/components/time/TimeRecordBlock.vue'
import { useTagColors } from '@/composables/useTagColors'
import { formatCivilDateLabel, formatYmdInZone, todayInZone } from '@/lib/datetime'
import { packIntervals, snapMs, type TimeInterval } from '@/lib/timePack'
import { tagsFromDescription } from '@/lib/timeTags'
import { useAuthStore } from '@/stores/auth'

const PX_PER_HOUR = 56
const DAY_MS = 24 * 60 * 60 * 1000

interface AxisItem extends TimeInterval {
  lane: 'planned' | 'actual'
  kind: 'event' | 'task'
  title: string
  color: string | null
  tags: string[]
  tagColorMap: Record<string, string | null>
  timeText: string
  record?: TimeRecordOut
  deleted?: boolean
  running?: boolean
  past?: boolean
  readOnly?: boolean
  hasReminder?: boolean
  calendarName?: string
  location?: string | null
  status?: string | null
  selected?: boolean
  draft?: boolean
}

const props = withDefaults(
  defineProps<{
    dayStarts: number[]
    records: TimeRecordOut[]
    events: EventOccurrenceOut[]
    tasks: TaskOccurrenceOut[]
    isToday: boolean
    selectedId?: number | null
    draft?: { started_at: string; ended_at: string | null } | null
  }>(),
  {
    dayStarts: () => [],
  },
)

const emit = defineEmits<{
  create: [startIso: string, endIso: string]
  patch: [id: number, startIso: string, endIso: string | null]
  select: [record: TimeRecordOut]
  context: [record: TimeRecordOut, event: MouseEvent]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const { colorFor } = useTagColors()
const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})
const collectionsById = computed(() => {
  const map = new Map<number, Collection>()
  for (const item of calendarsQuery.data.value?.items ?? []) map.set(item.id, item)
  return map
})
const now = useNow({ interval: 1000 })
const activeDayStart = ref<number | null>(null)
const dragDraft = ref<{ start: number; end: number } | null>(null)
let ignoreClickUntil = 0
const resizing = ref<{
  id: number
  edge: 'start' | 'end'
  start: number
  end: number | null
} | null>(null)

const hours = Array.from({ length: 24 }, (_, hour) => hour)
const multiDay = computed(() => props.dayStarts.length > 1)
const gridClass = computed(() =>
  props.dayStarts.length === 1
    ? 'grid-cols-[3.5rem_1fr]'
    : `grid-cols-[3.5rem_repeat(${props.dayStarts.length},minmax(0,1fr))]`,
)

function tagColorMapFor(names: readonly string[]): Record<string, string | null> {
  const map: Record<string, string | null> = {}
  for (const name of names) map[name] = colorFor(name) ?? null
  return map
}

function formatBlockTime(startMs: number, endMs: number): string {
  const startIso = new Date(startMs).toISOString()
  const endIso = new Date(endMs).toISOString()
  const startLabel = formatDragEdge(startIso, false, timeZone.value, locale.value, 'start')
  const endLabel = formatDragEdge(endIso, false, timeZone.value, locale.value, 'end')
  return `${startLabel} – ${endLabel}`
}

function collectionReadOnly(collectionId: number): boolean {
  const collection = collectionsById.value.get(collectionId)
  return collection ? isReadonlyCollection(collection) : true
}

function linkedColor(id: number): string | null {
  const event = props.events.find((item) => item.id === id)
  if (event) return event.collection_color
  return props.tasks.find((item) => item.id === id)?.collection_color ?? null
}

function linkedMeta(id: number, componentType: 'VEVENT' | 'VTODO' | null): {
  calendarName?: string
  location?: string | null
  status?: string | null
  kind: 'event' | 'task'
} {
  if (componentType === 'VTODO') {
    const task = props.tasks.find((item) => item.id === id)
    return {
      kind: 'task',
      calendarName: task?.collection_name ?? undefined,
      location: task?.location ?? null,
      status: task?.status ?? null,
    }
  }
  const event = props.events.find((item) => item.id === id)
  return {
    kind: 'event',
    calendarName: event?.collection_name ?? undefined,
    location: event?.location ?? null,
    status: event?.status ?? null,
  }
}

const axisItems = computed(() => {
  const items: AxisItem[] = []
  for (const event of props.events) {
    if (event.is_all_day) continue
    const start = Date.parse(event.instance_start)
    const end = Date.parse(event.instance_end)
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue
    items.push({
      id: `event:${event.id}:${event.recurrence_id ?? ''}`,
      lane: 'planned',
      kind: 'event',
      title: event.summary || t('app.time.untitled'),
      start,
      end,
      color: event.collection_color,
      tags: [...event.tags],
      tagColorMap: tagColorMapFor(event.tags),
      timeText: formatBlockTime(start, end),
      readOnly: collectionReadOnly(event.collection_id),
      hasReminder: event.has_alarms,
      calendarName: event.collection_name ?? undefined,
      location: event.location,
      status: event.status,
    })
  }
  for (const task of props.tasks) {
    if (task.undated || task.is_all_day) continue
    const start = Date.parse(task.instance_start ?? task.due ?? '')
    if (!Number.isFinite(start)) continue
    const rawEnd = task.instance_end ? Date.parse(task.instance_end) : start + 30 * 60_000
    const end = Number.isFinite(rawEnd) && rawEnd > start ? rawEnd : start + 30 * 60_000
    items.push({
      id: `task:${task.id}:${task.recurrence_id ?? ''}`,
      lane: 'planned',
      kind: 'task',
      title: task.summary || t('app.time.untitled'),
      start,
      end,
      color: task.collection_color,
      tags: [...task.tags],
      tagColorMap: tagColorMapFor(task.tags),
      timeText: formatBlockTime(start, end),
      readOnly: collectionReadOnly(task.collection_id),
      hasReminder: task.has_alarms,
      calendarName: task.collection_name ?? undefined,
      location: task.location,
      status: task.status,
    })
  }
  const nowMs = now.value.getTime()
  for (const record of props.records) {
    const start = Date.parse(record.started_at)
    const end = record.ended_at ? Date.parse(record.ended_at) : nowMs
    if (!Number.isFinite(start) || !Number.isFinite(end)) continue
    const tags = tagsFromDescription(record.description)
    const linked =
      record.linked_resource_id != null
        ? linkedMeta(record.linked_resource_id, record.linked_component_type)
        : { kind: 'event' as const }
    items.push({
      id: record.id,
      lane: 'actual',
      kind: linked.kind,
      start,
      end,
      record,
      title: record.description || record.linked_summary || t('app.time.untitled'),
      color: record.linked_resource_id != null ? linkedColor(record.linked_resource_id) : null,
      tags,
      tagColorMap: tagColorMapFor(tags),
      timeText: record.ended_at
        ? formatBlockTime(start, end)
        : `${formatDragEdge(record.started_at, false, timeZone.value, locale.value, 'start')} – …`,
      deleted: record.linked_summary != null && record.linked_resource_id == null,
      running: record.ended_at == null,
      past: record.ended_at != null && end <= nowMs,
      calendarName: linked.calendarName,
      location: linked.location,
      status: linked.status,
      selected: props.selectedId != null && record.id === props.selectedId,
    })
  }
  return items
})

const packedByDay = computed(() =>
  props.dayStarts.map((dayStartMs) => {
    const dayEndMs = dayStartMs + DAY_MS
    const dayItems = axisItems.value.filter(
      (item) => item.end > dayStartMs && item.start < dayEndMs,
    )
    return packIntervals(dayItems)
  }),
)

const editorDraftBlock = computed((): AxisItem | null => {
  const draft = props.draft
  if (!draft) return null
  const start = Date.parse(draft.started_at)
  const end = draft.ended_at ? Date.parse(draft.ended_at) : start + 15 * 60_000
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null
  return {
    id: 'editor-draft',
    lane: 'actual',
    kind: 'event',
    title: t('app.time.editor.create'),
    start,
    end,
    color: null,
    tags: [],
    tagColorMap: {},
    timeText: formatBlockTime(start, end),
    draft: true,
  }
})

function columnHeader(dayStartMs: number): string {
  const ymd = formatYmdInZone(new Date(dayStartMs), timeZone.value)
  const [year, month, day] = ymd.split('-').map(Number) as [number, number, number]
  const weekday = new Intl.DateTimeFormat(locale.value, {
    weekday: 'short',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(year, month - 1, day, 12)))
  return `${weekday} ${formatCivilDateLabel(ymd, locale.value)}`
}

function isDayToday(dayStartMs: number): boolean {
  if (!multiDay.value) return props.isToday
  return formatYmdInZone(new Date(dayStartMs), timeZone.value) === todayInZone(timeZone.value)
}

function dayIndexForMs(ms: number): number {
  return props.dayStarts.findIndex((dayStartMs, index) => {
    const dayEndMs = props.dayStarts[index + 1] ?? dayStartMs + DAY_MS
    return ms >= dayStartMs && ms < dayEndMs
  })
}

function msToY(ms: number, dayStartMs: number): number {
  return ((ms - dayStartMs) / DAY_MS) * (24 * PX_PER_HOUR)
}

function yToMs(y: number, dayStartMs: number): number {
  return dayStartMs + (y / (24 * PX_PER_HOUR)) * DAY_MS
}

function clip(
  start: number,
  end: number,
  dayStartMs: number,
): { top: number; height: number } | null {
  const topMs = Math.max(start, dayStartMs)
  const bottomMs = Math.min(end, dayStartMs + DAY_MS)
  if (bottomMs <= topMs) return null
  return { top: msToY(topMs, dayStartMs), height: Math.max(msToY(bottomMs, dayStartMs) - msToY(topMs, dayStartMs), 18) }
}

function nowTop(dayStartMs: number): number {
  return msToY(now.value.getTime(), dayStartMs)
}

function laneStyle(column: number, columns: number): { left: string; width: string } {
  const gap = 2
  const width = `calc((100% - ${(columns - 1) * gap}px) / ${columns})`
  const left = `calc(${column} * ((100% - ${(columns - 1) * gap}px) / ${columns} + ${gap}px))`
  return { left, width }
}

function pointerY(event: PointerEvent, el: HTMLElement): number {
  const rect = el.getBoundingClientRect()
  return Math.min(Math.max(event.clientY - rect.top, 0), 24 * PX_PER_HOUR)
}

function onDraftStart(event: PointerEvent, dayStart: number): void {
  if ((event.target as HTMLElement).closest('button, [data-testid="time-draft"], [data-testid="time-planned"]')) return
  const el = event.currentTarget as HTMLElement
  activeDayStart.value = dayStart
  const ms = snapMs(yToMs(pointerY(event, el), dayStart))
  dragDraft.value = { start: ms, end: ms + 15 * 60_000 }
  el.setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent): void {
  const dayStart = activeDayStart.value
  if (dayStart == null) return
  const el = event.currentTarget as HTMLElement
  const ms = snapMs(yToMs(pointerY(event, el), dayStart))
  if (dragDraft.value) {
    if (ms >= dragDraft.value.start) {
      dragDraft.value = {
        start: dragDraft.value.start,
        end: Math.max(ms, dragDraft.value.start + 15 * 60_000),
      }
    } else {
      dragDraft.value = { start: ms, end: dragDraft.value.start }
    }
    return
  }
  const resize = resizing.value
  if (!resize) return
  if (resize.edge === 'start') {
    resize.start = Math.min(ms, (resize.end ?? now.value.getTime()) - 15 * 60_000)
  } else if (resize.end != null) {
    resize.end = Math.max(ms, resize.start + 15 * 60_000)
  }
}

function onPointerUp(): void {
  if (dragDraft.value) {
    const { start, end } = dragDraft.value
    dragDraft.value = null
    activeDayStart.value = null
    if (end - start >= 15 * 60_000) {
      emit('create', new Date(start).toISOString(), new Date(end).toISOString())
    }
    return
  }
  const resize = resizing.value
  if (!resize) return
  resizing.value = null
  activeDayStart.value = null
  ignoreClickUntil = Date.now() + 250
  emit(
    'patch',
    resize.id,
    new Date(resize.start).toISOString(),
    resize.end == null ? null : new Date(resize.end).toISOString(),
  )
}

function onSelect(record: TimeRecordOut): void {
  if (Date.now() < ignoreClickUntil) return
  emit('select', record)
}

function onResize(record: TimeRecordOut, edge: 'start' | 'end', event: PointerEvent): void {
  event.preventDefault()
  activeDayStart.value = props.dayStarts[Math.max(dayIndexForMs(Date.parse(record.started_at)), 0)] ?? null
  resizing.value = {
    id: record.id,
    edge,
    start: Date.parse(record.started_at),
    end: record.ended_at ? Date.parse(record.ended_at) : null,
  }
  ;(event.currentTarget as HTMLElement)?.closest('[data-testid^="time-axis"]')?.setPointerCapture(event.pointerId)
}

function isDragging(item: AxisItem): boolean {
  return resizing.value?.id === item.record?.id
}

onBeforeUnmount(() => {
  dragDraft.value = null
  resizing.value = null
  activeDayStart.value = null
})
</script>

<template>
  <div class="min-h-0">
    <div v-if="multiDay" class="grid" :class="gridClass">
      <div />
      <div
        v-for="(dayStart, index) in dayStarts"
        :key="`head-${index}`"
        class="border-border text-content-muted border-l px-1 py-1 text-center text-xs font-medium tabular-nums"
        :data-testid="`time-column-header-${index}`"
      >
        {{ columnHeader(dayStart) }}
      </div>
    </div>
    <div class="grid" :class="gridClass" :style="{ height: `${24 * PX_PER_HOUR}px` }">
      <div class="relative">
        <div
          v-for="hour in hours"
          :key="hour"
          class="text-content-muted absolute right-2 -translate-y-1/2 text-xs tabular-nums"
          :style="{ top: `${hour * PX_PER_HOUR}px` }"
        >
          {{ String(hour).padStart(2, '0') }}:00
        </div>
      </div>
      <div
        v-for="(dayStart, index) in dayStarts"
        :key="`col-${index}`"
        :data-testid="multiDay ? `time-axis-${index}` : 'time-axis'"
        class="border-border relative border-l"
        @pointerdown.capture="onDraftStart($event, dayStart)"
        @pointermove="onPointerMove"
        @pointerup="onPointerUp"
      >
        <div
          v-for="hour in hours"
          :key="`h-${index}-${hour}`"
          class="border-border/60 absolute inset-x-0 border-t"
          :style="{ top: `${hour * PX_PER_HOUR}px` }"
        />
        <template v-for="item in packedByDay[index]" :key="item.id">
          <TimeRecordBlock
            v-if="clip(item.start, item.end, dayStart)"
            :title="item.title"
            :time-text="item.timeText"
            :tags="item.tags"
            :tag-color-map="item.tagColorMap"
            :kind="item.kind"
            :variant="item.lane"
            :running="item.running"
            :past="item.past"
            :deleted="item.deleted"
            :read-only="item.readOnly"
            :has-reminder="item.hasReminder"
            :selected="item.selected"
            :calendar-name="item.calendarName"
            :location="item.location ?? undefined"
            :status="item.status"
            :dragging="isDragging(item)"
            :color="item.color"
            :top="clip(item.start, item.end, dayStart)!.top"
            :height="clip(item.start, item.end, dayStart)!.height"
            v-bind="laneStyle(item.column, item.columns)"
            @select="item.record && onSelect(item.record)"
            @context="item.record && emit('context', item.record, $event)"
            @resize="(edge, event) => item.record && onResize(item.record, edge, event)"
          />
        </template>
        <TimeRecordBlock
          v-if="
            editorDraftBlock &&
            dayIndexForMs(editorDraftBlock.start) === index &&
            clip(editorDraftBlock.start, editorDraftBlock.end, dayStart)
          "
          :title="editorDraftBlock.title"
          :time-text="editorDraftBlock.timeText"
          :variant="editorDraftBlock.lane"
          :kind="editorDraftBlock.kind"
          :draft="true"
          :color="editorDraftBlock.color"
          :top="clip(editorDraftBlock.start, editorDraftBlock.end, dayStart)!.top"
          :height="clip(editorDraftBlock.start, editorDraftBlock.end, dayStart)!.height"
          left="0"
          width="100%"
        />
        <TimeRecordBlock
          v-if="
            dragDraft &&
            dayIndexForMs(dragDraft.start) === index &&
            clip(dragDraft.start, dragDraft.end, dayStart)
          "
          :title="t('app.time.editor.create')"
          :time-text="formatBlockTime(dragDraft.start, dragDraft.end)"
          variant="actual"
          kind="event"
          :draft="true"
          :top="clip(dragDraft.start, dragDraft.end, dayStart)!.top"
          :height="clip(dragDraft.start, dragDraft.end, dayStart)!.height"
          left="0"
          width="100%"
        />
        <div
          v-if="isDayToday(dayStart) && nowTop(dayStart) >= 0 && nowTop(dayStart) <= 24 * PX_PER_HOUR"
          class="bg-danger pointer-events-none absolute inset-x-0 h-px"
          :style="{ top: `${nowTop(dayStart)}px` }"
        />
      </div>
    </div>
  </div>
</template>
