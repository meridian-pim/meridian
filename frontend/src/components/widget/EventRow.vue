<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import { formatHm } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence
  tzid: string
  next: boolean
  current: boolean
  past: boolean
}>()

const { t } = useI18n()

const title = computed(() => (props.item.summary ?? '').trim() || t('widget.status.untitled'))
const timeLabel = computed(() => {
  if (props.item.is_all_day) return t('widget.status.allDay')
  return formatHm(props.item.instance_start, props.tzid)
})
const rowTags = computed(() => props.item.tags.slice(0, 2))
const barColor = computed(() => {
  if (props.next) return undefined
  return props.item.collection_color || undefined
})
</script>

<template>
  <div
    class="flex items-center gap-2 rounded-sm px-2 py-1 text-sm leading-tight transition-opacity duration-fast"
    :class="{
      'opacity-60': past && !current,
      'bg-brand/10': current,
    }"
  >
    <span
      class="w-[3px] shrink-0 self-stretch rounded-sm"
      :class="next ? 'bg-brand' : barColor ? undefined : 'bg-transparent'"
      :style="barColor ? { backgroundColor: barColor } : undefined"
      aria-hidden="true"
    />
    <span class="text-content-muted w-10 shrink-0 tabular-nums">{{ timeLabel }}</span>
    <WidgetLinkedText class="min-w-0 flex-1 truncate" :text="title" />
    <span
      v-for="tag in rowTags"
      :key="tag"
      class="text-content-muted max-w-16 shrink-0 truncate text-xs"
      >#{{ tag }}</span
    >
  </div>
</template>
