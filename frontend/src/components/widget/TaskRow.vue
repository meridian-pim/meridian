<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import {
  useTaskClock,
  occurrenceDueIso,
  occurrenceDueKey,
  overdueMs,
  useOverdueLabel,
} from '@/components/tasks/deadline'
import { formatDateTimeLabel } from '@/lib/datetime'
import { isTaskCompleted } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence
  tzid: string
  writable: boolean
}>()

const emit = defineEmits<{
  toggle: [item: WidgetOccurrence]
}>()

const { t, locale } = useI18n()

const title = computed(() => (props.item.summary ?? '').trim() || t('widget.status.untitled'))
const completed = computed(() => isTaskCompleted(props.item))
const clock = useTaskClock()
const formatLate = useOverdueLabel()
const overdue = computed(() => formatLate(overdueMs(props.item, clock.value, props.tzid)))
const dueLabel = computed(() => {
  const iso = occurrenceDueIso(props.item)
  if (!iso) return ''
  return props.item.is_all_day
    ? occurrenceDueKey(props.item, props.tzid)
    : formatDateTimeLabel(iso, locale.value, props.tzid)
})
const rowTags = computed(() => props.item.tags.slice(0, 2))

function onActivate(): void {
  if (!props.writable) return
  emit('toggle', props.item)
}
</script>

<template>
  <div
    class="flex items-start gap-2 rounded-sm px-2 py-1 text-sm leading-tight"
    :class="{
      'opacity-30': item.overlay_hidden,
      'opacity-50': completed && !item.overlay_hidden,
      'text-warning': overdue && !completed,
    }"
  >
    <span
      class="mt-1.5 size-2 shrink-0 rounded-full"
      :style="item.collection_color ? { backgroundColor: item.collection_color } : undefined"
      aria-hidden="true"
    />
    <button
      v-if="writable"
      type="button"
      class="text-content-muted mt-px w-4 shrink-0 cursor-pointer text-center"
      :aria-label="title"
      :aria-pressed="completed"
      @click="onActivate"
    >
      {{ completed ? '☑' : '□' }}
    </button>
    <span v-else class="text-content-muted mt-px w-4 shrink-0 text-center" aria-hidden="true">
      {{ completed ? '☑' : '□' }}
    </span>
    <div class="min-w-0 flex-1">
      <div class="flex min-w-0 items-baseline gap-2">
        <WidgetLinkedText class="min-w-0 flex-1 truncate" :text="title" />
        <span
          v-for="tag in rowTags"
          :key="tag"
          class="text-content-muted max-w-16 shrink-0 truncate text-xs"
          >#{{ tag }}</span
        >
      </div>
      <p
        v-if="dueLabel"
        class="mt-0.5 text-xs"
        :class="overdue ? 'text-warning' : 'text-content-muted'"
      >
        {{ dueLabel }} {{ overdue }}
      </p>
    </div>
  </div>
</template>
