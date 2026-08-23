<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

import { formatDragEdge } from './eventTime'
import { isTimedEventLive } from './occurrence'

const props = defineProps<{
  arg: EventDisplayInfo
  timeZone: string
}>()

const { t, locale } = useI18n()
const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
const isTask = computed(() => props.arg.event.extendedProps.kind === 'task')
const cancelled = computed(() => props.arg.event.extendedProps.cancelled === true)
const completed = computed(() => props.arg.event.extendedProps.completed === true)
const hasReminder = computed(() => props.arg.event.extendedProps.hasReminder === true)
const isMonth = computed(() => props.arg.view.type.startsWith('dayGrid'))
const showMeta = computed(() => !isMonth.value && !props.arg.isShort)
const showTime = computed(
  () => showMeta.value && !props.arg.event.allDay && Boolean(props.arg.timeText),
)
const emptyTitle = computed(() => !props.arg.event.title)
const titleText = computed(() => props.arg.event.title || t('app.calendar.untitled'))
const tagColors = computed(() => {
  const raw = props.arg.event.extendedProps.tagColors
  return Array.isArray(raw) ? (raw as string[]) : []
})
const tags = computed(() => {
  const raw = props.arg.event.extendedProps.tags
  return Array.isArray(raw) ? (raw as string[]) : []
})
const visibleTags = computed(() => tags.value.slice(0, 2))
const showTags = computed(() => showMeta.value && visibleTags.value.length > 0)
const calendarName = computed(() => {
  const name = props.arg.event.extendedProps.calendarName
  return typeof name === 'string' && name ? name : ''
})
const statusLabel = computed(() => {
  const key = String(props.arg.event.extendedProps.status ?? '').toUpperCase()
  if (key === 'CONFIRMED') return t('app.calendar.editor.statusConfirmed')
  if (key === 'TENTATIVE') return t('app.calendar.editor.statusTentative')
  if (key === 'CANCELLED') return t('app.calendar.editor.statusCancelled')
  if (key === 'COMPLETED') return t('app.calendar.editor.statusCompleted')
  return key || ''
})
const timeLine = computed(() => {
  if (props.arg.event.allDay) return t('app.calendar.editor.allDay')
  return props.arg.timeText || ''
})
const live = computed(
  () =>
    !cancelled.value &&
    !completed.value &&
    isTimedEventLive(props.arg.event.allDay, props.arg.event.start, props.arg.event.end, new Date()),
)
const showDragTimes = computed(
  () => props.arg.isDragging || props.arg.isMirror || props.arg.isResizing,
)
const dragStart = computed(() => {
  const iso = props.arg.event.startStr || props.arg.event.start?.toISOString() || ''
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'start')
})
const dragEnd = computed(() => {
  const iso = props.arg.event.endStr || props.arg.event.end?.toISOString() || ''
  if (!iso) return ''
  return formatDragEdge(iso, props.arg.event.allDay, props.timeZone, locale.value, 'end')
})
</script>

<template>
  <Tooltip :disabled="showDragTimes">
    <TooltipTrigger as-child>
      <div
        class="relative flex h-full min-h-0 w-full min-w-0 items-stretch overflow-hidden"
        :class="{ 'line-through': cancelled }"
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
        <span class="flex min-w-0 flex-1 items-center gap-1 px-1">
          <span
            v-if="live"
            class="bg-brand size-1.5 shrink-0 rounded-full"
            data-testid="event-live"
            aria-hidden="true"
          />
          <time v-if="showTime" class="text-xs tabular-nums shrink-0">{{ arg.timeText }}</time>
          <span class="truncate">{{ titleText }}</span>
          <span v-if="showTags" class="flex min-w-0 shrink items-center gap-1">
            <span
              v-for="name in visibleTags"
              :key="name"
              class="text-content-muted max-w-16 truncate text-xs"
            >
              #{{ name }}
            </span>
          </span>
          <Bell v-if="hasReminder" class="size-3 shrink-0" aria-hidden="true" />
          <Lock v-if="readOnly" class="size-3 shrink-0" aria-hidden="true" />
        </span>
        <span
          v-for="(color, index) in tagColors"
          :key="index"
          class="meridian-event-tag-bar"
          :style="{ backgroundColor: color }"
          aria-hidden="true"
        />
        <div
          v-if="showDragTimes && dragStart && dragEnd"
          class="pointer-events-none absolute inset-0 text-xs tabular-nums"
          aria-hidden="true"
        >
          <span
            data-testid="event-drag-start"
            :class="
              arg.event.allDay
                ? 'absolute top-1/2 left-1 -translate-y-1/2'
                : 'absolute top-0 left-1/2 -translate-x-1/2'
            "
          >
            {{ dragStart }}
          </span>
          <span
            data-testid="event-drag-end"
            :class="
              arg.event.allDay
                ? 'absolute top-1/2 right-1 -translate-y-1/2'
                : 'absolute bottom-0 left-1/2 -translate-x-1/2'
            "
          >
            {{ dragEnd }}
          </span>
        </div>
      </div>
    </TooltipTrigger>
    <TooltipContent>
      <div class="flex flex-col gap-0.5 text-left">
        <p class="font-medium">{{ titleText }}</p>
        <p v-if="isTask">{{ t('app.calendar.task') }}</p>
        <p v-if="timeLine">{{ timeLine }}</p>
        <p v-if="calendarName">{{ calendarName }}</p>
        <p v-if="tags.length">{{ tags.map((name) => `#${name}`).join(' ') }}</p>
        <p v-if="statusLabel">{{ statusLabel }}</p>
      </div>
    </TooltipContent>
  </Tooltip>
</template>
