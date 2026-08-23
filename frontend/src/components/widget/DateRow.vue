<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import WidgetLinkedText from '@/components/widget/WidgetLinkedText.vue'
import { displayTitleWithTags, relativeDateLabel } from '@/components/widget/status'
import type { WidgetOccurrence } from '@/components/widget/types'

const props = defineProps<{
  item: WidgetOccurrence
  today: string
  tzid: string
}>()

const { t } = useI18n()

const title = computed(() =>
  displayTitleWithTags(props.item.summary, props.item.tags) || t('widget.status.untitled'),
)
const when = computed(() =>
  relativeDateLabel(props.item.instance_start, props.today, props.tzid, t('widget.status.tomorrow')),
)
</script>

<template>
  <div class="flex items-baseline gap-2 px-2 py-1 text-sm leading-tight">
    <WidgetLinkedText class="min-w-0 truncate" :text="title" />
    <span v-if="when" class="text-content-muted ml-auto shrink-0 tabular-nums">{{ when }}</span>
  </div>
</template>
