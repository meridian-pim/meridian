<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

import { isTimedEventLive } from './occurrence'

const props = defineProps<{
  arg: EventDisplayInfo
}>()

const { t } = useI18n()
const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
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
</script>

<template>
  <Tooltip>
    <TooltipTrigger as-child>
      <div
        class="flex h-full min-h-0 w-full min-w-0 items-stretch overflow-hidden"
        :class="{ 'line-through': cancelled }"
        :aria-label="emptyTitle ? titleText : undefined"
      >
        <span
          class="meridian-event-bar"
          :class="{ 'meridian-event-bar-readonly': readOnly }"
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
      </div>
    </TooltipTrigger>
    <TooltipContent>
      <div class="flex flex-col gap-0.5 text-left">
        <p class="font-medium">{{ titleText }}</p>
        <p v-if="timeLine">{{ timeLine }}</p>
        <p v-if="calendarName">{{ calendarName }}</p>
        <p v-if="tags.length">{{ tags.map((name) => `#${name}`).join(' ') }}</p>
        <p v-if="statusLabel">{{ statusLabel }}</p>
      </div>
    </TooltipContent>
  </Tooltip>
</template>
