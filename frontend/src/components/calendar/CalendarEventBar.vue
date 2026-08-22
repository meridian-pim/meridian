<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock } from '@lucide/vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{
  arg: EventDisplayInfo
}>()

const { t } = useI18n()
const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
const cancelled = computed(() => props.arg.event.extendedProps.cancelled === true)
const hasReminder = computed(() => props.arg.event.extendedProps.hasReminder === true)
const showTime = computed(
  () => !props.arg.event.allDay && !props.arg.isShort && Boolean(props.arg.timeText),
)
const emptyTitle = computed(() => !props.arg.event.title)
const titleText = computed(() => props.arg.event.title || t('app.calendar.untitled'))
const tagColors = computed(() => {
  const raw = props.arg.event.extendedProps.tagColors
  return Array.isArray(raw) ? (raw as string[]) : []
})
</script>

<template>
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
    <span
      v-for="(color, index) in tagColors"
      :key="index"
      class="w-0.5 shrink-0 self-stretch"
      :style="{ backgroundColor: color }"
      aria-hidden="true"
    />
    <span class="flex min-w-0 flex-1 items-center gap-1 px-1">
      <time v-if="showTime" class="text-xs tabular-nums shrink-0">{{ arg.timeText }}</time>
      <span class="truncate">{{ titleText }}</span>
      <Bell v-if="hasReminder" class="size-3 shrink-0" aria-hidden="true" />
      <Lock v-if="readOnly" class="size-3 shrink-0" aria-hidden="true" />
    </span>
  </div>
</template>
