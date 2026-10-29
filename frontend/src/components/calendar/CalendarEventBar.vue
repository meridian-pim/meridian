<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock, LockOpen, SquareCheck, Timer } from '@lucide/vue'
import { useResizeObserver } from '@vueuse/core'
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import FollowCursorInfo from '@/components/common/FollowCursorInfo.vue'
import { Badge } from '@/components/ui/badge'
import { tagBadgeStyle } from '@/lib/tags'

import { formatCalendarRange, formatDragEdge, isAllDayMultiDay } from './eventTime'
import { isTimedEventLive } from './occurrence'

const TITLE_ONLY_WIDTH = 112

const props = defineProps<{
  arg: EventDisplayInfo
  timeZone: string
}>()

const { t, locale } = useI18n()
const barElement = ref<HTMLElement | null>(null)
const barHeight = ref(0)
const barWidth = ref(0)
const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
const overlay = computed(() => {
  const value = props.arg.event.extendedProps.overlay
  return value === 'patch' || value === 'hide' || value === 'add' || value === 'none'
    ? value
    : 'none'
})
const overlayMarked = computed(() => overlay.value === 'patch' || overlay.value === 'add')
const overlayHidden = computed(() => props.arg.event.extendedProps.overlayHidden === true)
const overlayHasCoverage = computed(
  () =>
    overlay.value === 'patch' ||
    overlay.value === 'add' ||
    overlay.value === 'hide' ||
    overlayHidden.value,
)
const isTask = computed(() => props.arg.event.extendedProps.kind === 'task')
const taskTimeRole = computed(() => {
  const value = props.arg.event.extendedProps.taskTimeRole
  return value === 'start' || value === 'end' ? value : null
})
const isTime = computed(() => props.arg.event.extendedProps.kind === 'time')
const running = computed(() => props.arg.event.extendedProps.running === true)
const cancelled = computed(() => props.arg.event.extendedProps.cancelled === true)
const completed = computed(() => props.arg.event.extendedProps.completed === true)
const hasReminder = computed(() => props.arg.event.extendedProps.hasReminder === true)
const isMonth = computed(() => props.arg.view.type.startsWith('dayGrid'))
const showTitleOnly = computed(() => barWidth.value > 0 && barWidth.value < TITLE_ONLY_WIDTH)
const detailLevel = computed(() => {
  if (isMonth.value || taskTimeRole.value || showTitleOnly.value) return 'compact'
  if (barHeight.value === 0) return props.arg.isShort ? 'compact' : 'full'
  if (barHeight.value >= 45) return 'full'
  if (barHeight.value >= 30) return 'time'
  return 'compact'
})
const showMeta = computed(() => detailLevel.value !== 'compact')
const showFullDetails = computed(() => detailLevel.value === 'full')
const eventStartIso = computed(
  () => props.arg.event.startStr || props.arg.event.start?.toISOString() || '',
)
const eventEndIso = computed(() => {
  const fromStr = props.arg.event.endStr
  if (typeof fromStr === 'string' && fromStr) return fromStr
  const end = props.arg.event.end
  return end ? end.toISOString() : null
})
const rangeText = computed(() =>
  formatCalendarRange(
    eventStartIso.value,
    eventEndIso.value,
    props.arg.event.allDay,
    props.timeZone,
    locale.value,
  ),
)
const barTimeText = computed(() => {
  if (!showMeta.value || taskTimeRole.value || !rangeText.value) return ''
  if (props.arg.event.allDay) {
    return isAllDayMultiDay(eventStartIso.value, eventEndIso.value, props.timeZone)
      ? rangeText.value
      : ''
  }
  return rangeText.value
})
const showTime = computed(() => Boolean(barTimeText.value))
const emptyTitle = computed(() => !props.arg.event.title)
const titleText = computed(() => props.arg.event.title || t('app.calendar.untitled'))
const tagColorMap = computed(() => {
  const raw = props.arg.event.extendedProps.tagColorMap
  return raw && typeof raw === 'object' ? (raw as Record<string, string | null>) : {}
})
const tags = computed(() => {
  const raw = props.arg.event.extendedProps.tags
  return Array.isArray(raw) ? (raw as string[]) : []
})
const visibleTags = computed(() => tags.value.slice(0, 2))
const showTags = computed(() => visibleTags.value.length > 0)
const showDetailRow = computed(
  () => showTime.value || (showFullDetails.value && (showTags.value || hasReminder.value)),
)
const showTagDots = computed(() => !showFullDetails.value && !showTitleOnly.value)
const showIcons = computed(() => showFullDetails.value && hasReminder.value)
const calendarName = computed(() => {
  const name = props.arg.event.extendedProps.calendarName
  return typeof name === 'string' && name ? name : ''
})
const location = computed(() => {
  const value = props.arg.event.extendedProps.location
  return typeof value === 'string' && value ? value : ''
})
const statusLabel = computed(() => {
  const key = String(props.arg.event.extendedProps.status ?? '').toUpperCase()
  if (key === 'CONFIRMED') return t('app.calendar.editor.statusConfirmed')
  if (key === 'TENTATIVE') return t('app.calendar.editor.statusTentative')
  if (key === 'CANCELLED') return t('app.calendar.editor.statusCancelled')
  if (key === 'COMPLETED') return t('app.calendar.editor.statusCompleted')
  return key || ''
})
const timeLine = computed(() => rangeText.value)
const live = computed(
  () =>
    !cancelled.value &&
    !completed.value &&
    (running.value ||
      isTimedEventLive(
        props.arg.event.allDay,
        props.arg.event.start,
        props.arg.event.end,
        new Date(),
      )),
)
const showDragTimes = computed(
  () => props.arg.isDragging || props.arg.isMirror || props.arg.isResizing,
)
const dragStart = computed(() => {
  const iso = eventStartIso.value
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'start')
})
const dragEnd = computed(() => {
  const iso = eventEndIso.value
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'end')
})

function colorForTag(name: string): string | null {
  return tagColorMap.value[name] ?? null
}

useResizeObserver(barElement, (entries) => {
  const { height, width } = entries[0]?.contentRect ?? {}
  if (height !== undefined && Math.abs(height - barHeight.value) > 0.5) {
    barHeight.value = height
  }
  if (width !== undefined && Math.abs(width - barWidth.value) > 0.5) {
    barWidth.value = width
  }
})
</script>

<template>
  <FollowCursorInfo :disabled="showDragTimes">
    <div
      ref="barElement"
      class="relative flex h-full min-h-0 w-full min-w-0 items-stretch"
      :class="{
        'overflow-hidden': !showDragTimes,
        'overflow-visible': showDragTimes,
        'line-through': cancelled || completed,
        'meridian-event-overlay': overlayMarked,
        'meridian-event-overlay-hidden': overlayHidden,
      }"
      :aria-label="emptyTitle ? titleText : undefined"
    >
      <span
        class="meridian-event-bar"
        :class="{
          'meridian-event-bar-readonly': readOnly && !isTask,
          'meridian-event-bar-task': isTask,
        }"
        aria-hidden="true"
      />
      <span
        v-if="taskTimeRole"
        class="pointer-events-none absolute inset-x-0 z-10 h-px"
        :class="taskTimeRole === 'start' ? 'top-0' : 'bottom-0'"
        :style="{ backgroundColor: 'var(--meridian-event-color)' }"
        :data-testid="`task-time-edge-${taskTimeRole}`"
        aria-hidden="true"
      />
      <span
        class="flex min-w-0 flex-1 px-1"
        :class="showDetailRow ? 'flex-col items-stretch justify-start gap-0' : 'items-start gap-1'"
      >
        <span class="flex min-w-0 items-center gap-1">
          <span
            v-if="live && !showTitleOnly"
            class="bg-brand size-1.5 shrink-0 rounded-full"
            data-testid="event-live"
            aria-hidden="true"
          />
          <LockOpen
            v-if="readOnly && showMeta && overlayHasCoverage"
            class="size-3 shrink-0"
            data-testid="event-readonly-lock"
            :aria-label="t('app.calendar.readonlyOverlayLock')"
          />
          <Lock
            v-else-if="readOnly && showMeta"
            class="size-3 shrink-0"
            data-testid="event-readonly-lock"
            :aria-label="t('app.calendar.readonlyLock')"
          />
          <SquareCheck v-if="isTask && !showTitleOnly" class="size-3 shrink-0" aria-hidden="true" />
          <Timer v-if="isTime && !showTitleOnly" class="size-3 shrink-0" aria-hidden="true" />
          <span class="truncate font-medium" data-calendar-event-title>{{ titleText }}</span>
          <span v-if="showTagDots" class="flex min-w-0 shrink items-center gap-1">
            <span
              v-for="name in visibleTags"
              :key="name"
              class="size-1.5 shrink-0 rounded-full"
              :class="{ 'bg-content-muted': !colorForTag(name) }"
              :style="colorForTag(name) ? { backgroundColor: colorForTag(name)! } : undefined"
              :title="name"
              aria-hidden="true"
            />
          </span>
        </span>
        <span
          v-if="showDetailRow"
          class="flex min-w-0 shrink items-center gap-1 overflow-hidden text-xs"
        >
          <time v-if="showTime" class="shrink-0 tabular-nums">{{ barTimeText }}</time>
          <span v-if="showFullDetails && showTags" class="flex min-w-0 shrink items-center gap-1">
            <Badge
              v-for="name in visibleTags"
              :key="name"
              class="max-w-16 truncate px-1 py-0 text-[10px] leading-4"
              :variant="colorForTag(name) ? undefined : 'outline'"
              :style="tagBadgeStyle(colorForTag(name) ?? undefined)"
            >
              #{{ name }}
            </Badge>
          </span>
          <Bell v-if="showIcons" class="size-3 shrink-0" aria-hidden="true" />
        </span>
      </span>
      <div
        v-if="showDragTimes && (dragStart || dragEnd)"
        class="pointer-events-none absolute inset-0 z-10 text-xs tabular-nums text-content"
        aria-hidden="true"
      >
        <span
          v-if="dragStart"
          data-testid="event-drag-start"
          class="meridian-event-drag-edge"
          :class="
            arg.event.allDay
              ? 'absolute top-1/2 right-full mr-1 -translate-y-1/2'
              : 'absolute bottom-full left-1/2 mb-0.5 -translate-x-1/2'
          "
        >
          {{ dragStart }}
        </span>
        <span
          v-if="dragEnd"
          data-testid="event-drag-end"
          class="meridian-event-drag-edge"
          :class="
            arg.event.allDay
              ? 'absolute top-1/2 left-full ml-1 -translate-y-1/2'
              : 'absolute top-full left-1/2 mt-0.5 -translate-x-1/2'
          "
        >
          {{ dragEnd }}
        </span>
      </div>
    </div>
    <template #content>
      <div class="flex flex-col gap-0.5 text-left">
        <p class="line-clamp-2 font-semibold">{{ titleText }}</p>
        <p v-if="isTask">{{ t('app.calendar.task') }}</p>
        <p v-if="isTime">{{ t('app.calendar.timeRecord') }}</p>
        <p v-if="isTime && running">{{ t('app.time.running') }}</p>
        <p v-if="timeLine">{{ t('app.calendar.details.time') }}：{{ timeLine }}</p>
        <p v-if="location" class="line-clamp-2">
          {{ t('app.calendar.preview.location') }}：{{ location }}
        </p>
        <p v-if="calendarName" class="line-clamp-2">
          {{ t('app.calendar.preview.calendar') }}：{{ calendarName }}
        </p>
        <p v-if="tags.length" class="line-clamp-2">
          {{ t('app.calendar.filter.tag') }}：{{ tags.map((name) => `#${name}`).join(' ') }}
        </p>
        <p v-if="statusLabel">{{ t('app.calendar.editor.status') }}：{{ statusLabel }}</p>
      </div>
    </template>
  </FollowCursorInfo>
</template>
