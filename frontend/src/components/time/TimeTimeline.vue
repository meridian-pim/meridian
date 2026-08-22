<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { useNow } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import type { EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import type { TimeRecordOut } from '@/api/time'
import TimeRecordBlock from '@/components/time/TimeRecordBlock.vue'
import { packIntervals, snapMs, type TimeInterval } from '@/lib/timePack'

const PX_PER_HOUR = 56
const DAY_MS = 24 * 60 * 60 * 1000

export interface PlannedBlock {
  id: string
  resourceId: number
  kind: 'event' | 'task'
  title: string
  start: number
  end: number
}

const props = defineProps<{
  dayStartMs: number
  records: TimeRecordOut[]
  events: EventOccurrenceOut[]
  tasks: TaskOccurrenceOut[]
  isToday: boolean
}>()

const emit = defineEmits<{
  create: [startIso: string, endIso: string]
  patch: [id: number, startIso: string, endIso: string | null]
  select: [record: TimeRecordOut]
  context: [record: TimeRecordOut, event: MouseEvent]
}>()

const { t } = useI18n()
const now = useNow({ interval: 1000 })
const axis = ref<HTMLElement | null>(null)
const draft = ref<{ start: number; end: number } | null>(null)
let ignoreClickUntil = 0
const resizing = ref<{
  id: number
  edge: 'start' | 'end'
  start: number
  end: number | null
} | null>(null)

const hours = Array.from({ length: 24 }, (_, hour) => hour)

const planned = computed(() => {
  const items: PlannedBlock[] = []
  for (const event of props.events) {
    if (event.is_all_day) continue
    const start = Date.parse(event.instance_start)
    const end = Date.parse(event.instance_end)
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) continue
    items.push({
      id: `event:${event.id}:${event.recurrence_id ?? ''}`,
      resourceId: event.id,
      kind: 'event',
      title: event.summary || t('app.time.untitled'),
      start,
      end,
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
      resourceId: task.id,
      kind: 'task',
      title: task.summary || t('app.time.untitled'),
      start,
      end,
    })
  }
  return packIntervals(items)
})

interface ActualBlock extends TimeInterval {
  record: TimeRecordOut
  title: string
  deleted: boolean
  running: boolean
}

const actual = computed(() => {
  const items: ActualBlock[] = []
  const nowMs = now.value.getTime()
  for (const record of props.records) {
    const start = Date.parse(record.started_at)
    const end = record.ended_at ? Date.parse(record.ended_at) : nowMs
    if (!Number.isFinite(start) || !Number.isFinite(end)) continue
    items.push({
      id: record.id,
      start,
      end,
      record,
      title: record.description || record.linked_summary || t('app.time.untitled'),
      deleted: record.linked_summary != null && record.linked_resource_id == null,
      running: record.ended_at == null,
    })
  }
  return packIntervals(items)
})

const nowTop = computed(() => msToY(now.value.getTime()))

function msToY(ms: number): number {
  return ((ms - props.dayStartMs) / DAY_MS) * (24 * PX_PER_HOUR)
}

function yToMs(y: number): number {
  return props.dayStartMs + (y / (24 * PX_PER_HOUR)) * DAY_MS
}

function clip(start: number, end: number): { top: number; height: number } | null {
  const topMs = Math.max(start, props.dayStartMs)
  const bottomMs = Math.min(end, props.dayStartMs + DAY_MS)
  if (bottomMs <= topMs) return null
  return { top: msToY(topMs), height: Math.max(msToY(bottomMs) - msToY(topMs), 18) }
}

function laneStyle(column: number, columns: number): { left: string; width: string } {
  const gap = 2
  const width = `calc((100% - ${(columns - 1) * gap}px) / ${columns})`
  const left = `calc(${column} * ((100% - ${(columns - 1) * gap}px) / ${columns} + ${gap}px))`
  return { left, width }
}

function pointerY(event: PointerEvent): number {
  const rect = axis.value?.getBoundingClientRect()
  if (!rect) return 0
  return Math.min(Math.max(event.clientY - rect.top, 0), 24 * PX_PER_HOUR)
}

function onDraftStart(event: PointerEvent): void {
  if ((event.target as HTMLElement).closest('button')) return
  const ms = snapMs(yToMs(pointerY(event)))
  draft.value = { start: ms, end: ms + 15 * 60_000 }
  axis.value?.setPointerCapture(event.pointerId)
}

function onPointerMove(event: PointerEvent): void {
  const ms = snapMs(yToMs(pointerY(event)))
  if (draft.value) {
    if (ms >= draft.value.start) draft.value = { start: draft.value.start, end: Math.max(ms, draft.value.start + 15 * 60_000) }
    else draft.value = { start: ms, end: draft.value.start }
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
  if (draft.value) {
    const { start, end } = draft.value
    draft.value = null
    if (end - start >= 15 * 60_000) {
      emit('create', new Date(start).toISOString(), new Date(end).toISOString())
    }
    return
  }
  const resize = resizing.value
  if (!resize) return
  resizing.value = null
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
  resizing.value = {
    id: record.id,
    edge,
    start: Date.parse(record.started_at),
    end: record.ended_at ? Date.parse(record.ended_at) : null,
  }
  axis.value?.setPointerCapture(event.pointerId)
}

onBeforeUnmount(() => {
  draft.value = null
  resizing.value = null
})
</script>

<template>
  <div class="min-h-0 overflow-auto">
    <div class="text-content-muted mb-1 grid grid-cols-[3.5rem_1fr_1fr] text-xs">
      <span />
      <span>{{ t('app.time.planned') }}</span>
      <span>{{ t('app.time.actual') }}</span>
    </div>
    <div
      ref="axis"
      class="relative grid grid-cols-[3.5rem_1fr_1fr]"
      :style="{ height: `${24 * PX_PER_HOUR}px` }"
      @pointerdown="onDraftStart"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
    >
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
      <div class="border-border relative border-l">
        <div
          v-for="hour in hours"
          :key="`p-${hour}`"
          class="border-border/60 absolute inset-x-0 border-t"
          :style="{ top: `${hour * PX_PER_HOUR}px` }"
        />
        <template v-for="item in planned" :key="item.id">
          <div
            v-if="clip(item.start, item.end)"
            class="bg-surface-sunken text-content-muted pointer-events-none absolute overflow-hidden rounded-md px-1.5 py-0.5 text-xs"
            :style="{
              top: `${clip(item.start, item.end)!.top}px`,
              height: `${clip(item.start, item.end)!.height}px`,
              ...laneStyle(item.column, item.columns),
            }"
          >
            <span class="block truncate">{{ item.title }}</span>
          </div>
        </template>
      </div>
      <div class="border-border relative border-l">
        <div
          v-for="hour in hours"
          :key="`a-${hour}`"
          class="border-border/60 absolute inset-x-0 border-t"
          :style="{ top: `${hour * PX_PER_HOUR}px` }"
        />
        <template v-for="item in actual" :key="item.id">
          <TimeRecordBlock
            v-if="clip(item.start, item.end)"
            :title="item.title"
            :running="item.running"
            :deleted="item.deleted"
            :top="clip(item.start, item.end)!.top"
            :height="clip(item.start, item.end)!.height"
            v-bind="laneStyle(item.column, item.columns)"
            @select="onSelect(item.record)"
            @context="emit('context', item.record, $event)"
            @resize="(edge, event) => onResize(item.record, edge, event)"
          />
        </template>
        <div
          v-if="draft && clip(draft.start, draft.end)"
          class="border-brand/50 bg-brand/20 pointer-events-none absolute rounded-md border border-dashed"
          :style="{
            top: `${clip(draft.start, draft.end)!.top}px`,
            height: `${clip(draft.start, draft.end)!.height}px`,
            left: '0',
            width: '100%',
          }"
        />
      </div>
      <div
        v-if="isToday && nowTop >= 0 && nowTop <= 24 * PX_PER_HOUR"
        class="bg-danger pointer-events-none absolute left-14 right-0 h-px"
        :style="{ top: `${nowTop}px` }"
      />
    </div>
  </div>
</template>
