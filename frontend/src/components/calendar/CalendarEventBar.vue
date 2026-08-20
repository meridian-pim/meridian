<script setup lang="ts">
import type { EventDisplayInfo } from '@fullcalendar/vue3'
import { Bell, Lock } from '@lucide/vue'
import { computed } from 'vue'

const props = defineProps<{
  arg: EventDisplayInfo
}>()

const readOnly = computed(() => props.arg.event.extendedProps.readOnly === true)
const cancelled = computed(() => props.arg.event.extendedProps.cancelled === true)
const hasReminder = computed(() => props.arg.event.extendedProps.hasReminder === true)
const showTime = computed(
  () => !props.arg.event.allDay && !props.arg.isShort && Boolean(props.arg.timeText),
)
</script>

<template>
  <div
    class="flex h-full min-h-0 w-full min-w-0 items-stretch overflow-hidden"
    :class="{ 'line-through': cancelled }"
  >
    <span
      class="meridian-event-bar"
      :class="{ 'meridian-event-bar-readonly': readOnly }"
      aria-hidden="true"
    />
    <span class="flex min-w-0 flex-1 items-center gap-1 px-1">
      <time v-if="showTime" class="text-xs tabular-nums shrink-0">{{ arg.timeText }}</time>
      <span class="truncate">{{ arg.event.title }}</span>
      <Bell v-if="hasReminder" class="size-3 shrink-0" aria-hidden="true" />
      <Lock
        v-if="readOnly"
        class="size-3 shrink-0 opacity-0 group-hover:opacity-100 group-focus-within:opacity-100"
        aria-hidden="true"
      />
    </span>
  </div>
</template>
