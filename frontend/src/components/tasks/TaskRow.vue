<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Bell, Lock } from '@lucide/vue'

import type { TaskOccurrenceOut } from '@/api/tasks'
import { Checkbox } from '@/components/ui/checkbox'
import { isTaskCompleted, isTaskOverdue } from '@/components/tasks/grouping'
import { calendarDateKey, todayKey } from '@/components/tasks/dates'
import { priorityBand } from '@/components/tasks/priority'
import { occurrenceRowKey } from '@/components/tasks/complete'

const props = defineProps<{
  item: TaskOccurrenceOut
  readonly: boolean
  now?: Date
}>()

const emit = defineEmits<{
  toggle: [completed: boolean]
  open: []
}>()

const { t, locale } = useI18n()

const completed = computed(() => isTaskCompleted(props.item))
const overdue = computed(() => isTaskOverdue(props.item, todayKey(props.now)))
const dueLabel = computed(() => {
  if (props.item.undated) return ''
  const iso = props.item.due ?? props.item.instance_start
  if (!iso) return ''
  if (!props.item.is_all_day) {
    const date = new Date(iso)
    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat(locale.value, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(date)
    }
  }
  const key = calendarDateKey(iso, props.item.is_all_day)
  if (!key) return ''
  const [y, m, d] = key.split('-').map(Number)
  if (!y || !m || !d) return key
  return new Intl.DateTimeFormat(locale.value, { month: 'short', day: 'numeric' }).format(
    new Date(y, m - 1, d),
  )
})
const priorityLabel = computed(() => {
  const band = priorityBand(props.item.priority)
  if (band === 'none') return ''
  return t(`app.tasks.priority.${band}`)
})

function onChecked(value: boolean | 'indeterminate'): void {
  if (props.readonly) return
  if (value === 'indeterminate') return
  emit('toggle', value)
}
</script>

<template>
  <li
    :data-task-key="occurrenceRowKey(item)"
    :data-completed="completed ? 'true' : 'false'"
    :data-overdue="overdue ? 'true' : 'false'"
    class="border-border-subtle flex h-10 items-center gap-3 border-b px-4 transition-opacity duration-fast"
    :class="completed && 'opacity-50'"
  >
    <span
      class="size-2 shrink-0 rounded-full"
      :class="readonly && 'readonly-stripe'"
      :style="item.collection_color ? { backgroundColor: item.collection_color } : undefined"
    />
    <Lock v-if="readonly" class="text-readonly size-4 shrink-0" />
    <Checkbox
      v-else
      :model-value="completed"
      :aria-label="completed ? t('app.tasks.incomplete') : t('app.tasks.complete')"
      class="duration-fast"
      @update:model-value="onChecked"
      @click.stop
    />
    <button
      type="button"
      class="flex min-w-0 flex-1 items-center gap-2 text-left"
      @click="emit('open')"
    >
      <span
        class="text-content min-w-0 flex-1 truncate text-sm"
        :class="completed && 'text-content-muted line-through'"
      >
        {{ item.summary }}
      </span>
      <Bell v-if="item.has_alarms" class="text-content-muted size-3 shrink-0" />
      <span v-if="priorityLabel" class="text-content-muted text-xs">{{ priorityLabel }}</span>
      <span v-if="item.undated" class="sr-only">{{ t('app.tasks.dueNone') }}</span>
      <span
        v-else-if="dueLabel"
        class="text-xs tabular-nums"
        :class="overdue && !completed ? 'text-warning' : 'text-content-muted'"
      >
        {{ dueLabel }}
      </span>
    </button>
  </li>
</template>
