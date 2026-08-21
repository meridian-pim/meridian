<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import { displayTitleWithTags, formatHm } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence | null
  tzid: string
}>()

const { t } = useI18n()

const title = computed(() =>
  displayTitleWithTags(props.item?.summary, props.item?.tags ?? []) || t('widget.status.untitled'),
)
const timeLabel = computed(() => {
  if (!props.item) return ''
  if (props.item.is_all_day) return t('widget.status.allDay')
  return formatHm(props.item.instance_start, props.tzid)
})
</script>

<template>
  <div v-if="item" class="widget-next-breath border-brand/40 min-w-0 border-l-[3px] px-3 py-2">
    <p class="text-content-muted text-[11px] tracking-wide uppercase">{{ t('widget.clock.next') }}</p>
    <p class="mt-1 flex min-w-0 items-baseline gap-2">
      <span class="text-content-muted shrink-0 text-sm tabular-nums">{{ timeLabel }}</span>
      <WidgetLinkedText class="min-w-0 truncate text-sm font-medium" :text="title" />
    </p>
  </div>
  <p v-else class="text-content-muted px-3 py-2 text-xs">{{ t('widget.empty.events') }}</p>
</template>
