<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import { displayTitleWithTags, formatHm } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence
  tzid: string
  next: boolean
  current: boolean
  past: boolean
}>()

const { t } = useI18n()

const title = computed(() =>
  displayTitleWithTags(props.item.summary, props.item.tags) || t('widget.status.untitled'),
)
const timeLabel = computed(() => {
  if (props.item.is_all_day) return t('widget.status.allDay')
  return formatHm(props.item.instance_start, props.tzid)
})
</script>

<template>
  <div
    class="flex items-baseline gap-2 rounded-sm px-2 py-1 text-xs leading-tight transition-opacity duration-fast"
    :class="{
      'opacity-60': past && !current,
      'bg-brand/10': current,
      'border-l-brand border-l-[3px]': next,
      'border-l-transparent border-l-[3px]': !next,
    }"
  >
    <span class="text-content-muted w-10 shrink-0 tabular-nums">{{ timeLabel }}</span>
    <WidgetLinkedText class="min-w-0 truncate" :text="title" />
  </div>
</template>
