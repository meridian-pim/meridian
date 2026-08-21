<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { TaskOccurrenceOut, TaskOut } from '@/api/tasks'
import LinkedText from '@/components/common/LinkedText.vue'
import { Badge } from '@/components/ui/badge'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  task: TaskOut
  occurrence: TaskOccurrenceOut | null
  collectionName?: string | null
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()

const due = computed(() => props.occurrence?.due ?? props.task.due)
const dueText = computed(() => {
  if (!due.value) return t('app.tasks.dueNone')
  if (props.task.time_type === 'date') return due.value.slice(0, 10)
  const date = new Date(due.value)
  if (Number.isNaN(date.getTime())) return due.value
  return new Intl.DateTimeFormat(locale.value, {
    timeZone: auth.user?.default_tzid ?? props.task.tzid ?? 'UTC',
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
})
</script>

<template>
  <section class="bg-surface-sunken mb-4 flex flex-col gap-3 rounded-lg p-3">
    <h3 class="text-content text-base font-semibold">
      <LinkedText :text="task.summary || t('app.overview.untitled')" resource-kind="task" />
    </h3>
    <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
      <dt class="text-content-muted">{{ t('app.tasks.form.due') }}</dt>
      <dd class="text-content tabular-nums">{{ dueText }}</dd>
      <template v-if="collectionName">
        <dt class="text-content-muted">{{ t('app.tasks.filter.calendar') }}</dt>
        <dd class="text-content">{{ collectionName }}</dd>
      </template>
      <template v-if="task.status">
        <dt class="text-content-muted">{{ t('app.calendar.editor.status') }}</dt>
        <dd class="text-content">{{ task.status }}</dd>
      </template>
    </dl>
    <div v-if="task.tags.length" class="flex flex-wrap gap-1">
      <RouterLink
        v-for="tag in task.tags"
        :key="tag"
        :to="{ name: 'app-tasks', query: { view: 'all', tag } }"
      >
        <Badge variant="secondary">#{{ tag }}</Badge>
      </RouterLink>
    </div>
    <p v-if="task.description" class="text-content text-sm">
      <LinkedText :text="task.description" resource-kind="task" multiline />
    </p>
  </section>
</template>
