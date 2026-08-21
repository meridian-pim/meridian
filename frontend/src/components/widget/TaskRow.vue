<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import { displayTitleWithTags, isTaskCompleted, isTaskOverdue } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence
  today: string
  tzid: string
  writable: boolean
}>()

const emit = defineEmits<{
  toggle: [item: WidgetOccurrence]
}>()

const { t } = useI18n()

const title = computed(() =>
  displayTitleWithTags(props.item.summary, props.item.tags) || t('widget.status.untitled'),
)
const completed = computed(() => isTaskCompleted(props.item))
const overdue = computed(() => isTaskOverdue(props.item, props.today, props.tzid))

function onActivate(): void {
  if (!props.writable) return
  emit('toggle', props.item)
}
</script>

<template>
  <div
    class="flex items-start gap-2 rounded-sm px-2 py-1 text-xs leading-tight"
    :class="{
      'opacity-50': completed,
      'text-warning': overdue && !completed,
    }"
  >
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
      <WidgetLinkedText class="truncate" :text="title" />
      <p v-if="overdue && !completed" class="text-warning mt-0.5 text-[11px]">
        {{ t('widget.status.overdue') }}
      </p>
    </div>
  </div>
</template>
