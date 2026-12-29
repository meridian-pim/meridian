<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TaskOccurrenceOut, TaskOut } from '@/api/tasks'
import LinkedText from '@/components/common/LinkedText.vue'
import ResourceComments from '@/components/common/ResourceComments.vue'
import { loadMarkdownBody } from '@/components/form/markdown'
import StartTimerButton from '@/components/time/StartTimerButton.vue'
import TrackedTimeSection from '@/components/time/TrackedTimeSection.vue'
import { Badge } from '@/components/ui/badge'
import { useTaskClock, overdueMs, useOverdueLabel } from './deadline'
import { occurrenceDueIso, occurrenceDueKey } from '@/components/tasks/grouping'
import { useTagColors } from '@/composables/useTagColors'
import { tagBadgeStyle } from '@/lib/tags'
import { useAuthStore } from '@/stores/auth'

const MarkdownBody = defineAsyncComponent(() => loadMarkdownBody())

const props = defineProps<{
  task: TaskOut
  occurrence: TaskOccurrenceOut | null
  collectionName?: string | null
}>()

const emit = defineEmits<{
  filterTag: [tag: string]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()
const { colorFor } = useTagColors()

const STATUS_I18N = {
  'NEEDS-ACTION': 'needsAction',
  'IN-PROCESS': 'inProcess',
  COMPLETED: 'completed',
  CANCELLED: 'cancelled',
} as const

const clock = useTaskClock()
const formatLate = useOverdueLabel()
const overdue = computed(() => {
  const zone = auth.user?.default_tzid ?? props.task.tzid ?? 'UTC'
  if (
    props.task.status === 'COMPLETED' ||
    props.task.status === 'CANCELLED' ||
    props.task.percent_complete === 100
  )
    return ''
  const item = props.occurrence ?? { ...props.task, is_all_day: props.task.time_type === 'date' }
  return formatLate(overdueMs(item, clock.value, zone))
})
const dueIso = computed(() => {
  const occ = props.occurrence
  if (occ && !occ.undated) return occurrenceDueIso(occ)
  return props.task.due
})
const dueText = computed(() => {
  const occ = props.occurrence
  if (occ && !occ.undated) {
    const key = occurrenceDueKey(occ, auth.user?.default_tzid ?? 'UTC')
    if (!key) return t('app.tasks.dueNone')
    if (occ.is_all_day || props.task.time_type === 'date') return key
  } else if (!dueIso.value) {
    return t('app.tasks.dueNone')
  } else if (props.task.time_type === 'date') {
    return dueIso.value.slice(0, 10)
  }
  const date = new Date(dueIso.value ?? '')
  if (Number.isNaN(date.getTime())) return dueIso.value || t('app.tasks.dueNone')
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: auth.user?.default_tzid ?? props.task.tzid ?? 'UTC',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
})

const statusText = computed(() => {
  const raw = props.task.status
  if (!raw) return ''
  const key = STATUS_I18N[raw.toUpperCase() as keyof typeof STATUS_I18N]
  return key ? t(`app.tasks.status.${key}`) : raw
})
</script>

<template>
  <section class="bg-surface-sunken mb-4 flex flex-col gap-3 rounded-lg p-3">
    <h3 class="text-content text-base font-semibold">
      <LinkedText :text="task.summary || t('app.overview.untitled')" resource-kind="task" />
    </h3>
    <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
      <dt class="text-content-muted">{{ t('app.tasks.form.due') }}</dt>
      <dd class="text-content tabular-nums">
        {{ dueText }} <span class="text-warning">{{ overdue }}</span>
      </dd>
      <template v-if="collectionName">
        <dt class="text-content-muted">{{ t('app.tasks.filter.calendar') }}</dt>
        <dd class="text-content">{{ collectionName }}</dd>
      </template>
      <template v-if="task.status">
        <dt class="text-content-muted">{{ t('app.calendar.editor.status') }}</dt>
        <dd class="text-content">{{ statusText }}</dd>
      </template>
    </dl>
    <div v-if="task.tags.length" class="flex flex-wrap gap-1">
      <button v-for="tag in task.tags" :key="tag" type="button" @click="emit('filterTag', tag)">
        <Badge variant="secondary" :style="tagBadgeStyle(colorFor(tag))">#{{ tag }}</Badge>
      </button>
    </div>
    <div v-if="task.description" class="text-content text-sm">
      <MarkdownBody :text="task.description" />
    </div>
    <ResourceComments target-type="task" :target-ref="task.id" />
    <TrackedTimeSection :resource-id="task.id" />
    <StartTimerButton :resource-id="task.id" :description="task.summary || ''" />
  </section>
</template>
