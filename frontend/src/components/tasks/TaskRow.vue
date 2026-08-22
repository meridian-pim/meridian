<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Bell, Lock } from '@lucide/vue'

import type { TaskOccurrenceOut } from '@/api/tasks'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import { Checkbox } from '@/components/ui/checkbox'
import { isTaskCompleted, isTaskOverdue, occurrenceDueKey } from '@/components/tasks/grouping'
import { todayKey } from '@/components/tasks/dates'
import { priorityBand } from '@/components/tasks/priority'
import { occurrenceRowKey } from '@/components/tasks/complete'
import { useTagColors } from '@/composables/useTagColors'

const props = defineProps<{
  item: TaskOccurrenceOut
  readonly: boolean
  now?: Date
  selected?: boolean
}>()

const emit = defineEmits<{
  toggle: [completed: boolean]
  open: []
  edit: []
  delete: []
  history: []
}>()

const { t, locale } = useI18n()
const { colorFor } = useTagColors()

const completed = computed(() => isTaskCompleted(props.item))
const overdue = computed(() => isTaskOverdue(props.item, todayKey(props.now)))
const dueLabel = computed(() => {
  if (props.item.undated) return ''
  const iso = props.item.instance_start ?? props.item.due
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
  const key = occurrenceDueKey(props.item)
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
const priorityClass = computed(() => {
  const band = priorityBand(props.item.priority)
  if (band === 'high') return 'text-danger'
  if (band === 'medium') return 'text-warning'
  return 'text-content-muted'
})
const rowTags = computed(() =>
  props.item.tags.slice(0, 2).map((name) => ({ name, color: colorFor(name) })),
)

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
    class="border-border-subtle border-b"
    :class="[
      completed && 'opacity-50',
      selected && 'bg-surface-sunken',
      overdue && !completed && 'border-l-warning bg-warning/15 border-l-2',
    ]"
    :aria-current="selected ? 'true' : undefined"
  >
  <ItemContextMenu
    :can-edit="!readonly"
    :can-delete="!readonly"
    has-history
    @details="emit('open')"
    @edit="emit('edit')"
    @delete="emit('delete')"
    @history="emit('history')"
  >
  <div
    class="flex min-h-10 items-center gap-3 px-4 transition-opacity duration-fast"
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
      class="flex min-w-0 flex-1 items-center gap-2 py-1 text-left"
      @click="emit('open')"
    >
      <span
        class="text-content min-w-0 flex-1 truncate text-sm"
        :class="completed && 'text-content-muted line-through'"
        :title="item.summary || undefined"
      >
        {{ item.summary }}
      </span>
      <span
        v-for="tag in rowTags"
        :key="tag.name"
        class="max-w-16 shrink-0 truncate text-xs"
        :class="tag.color ? undefined : 'text-content-muted'"
        :style="tag.color ? { color: tag.color } : undefined"
        >#{{ tag.name }}</span
      >
      <Bell
        v-if="item.has_alarms"
        class="text-content-muted size-3 shrink-0"
        :aria-label="t('form.reminder.label')"
      />
      <span v-if="priorityLabel" class="shrink-0 text-xs" :class="priorityClass">{{
        priorityLabel
      }}</span>
      <span v-if="item.undated" class="sr-only">{{ t('app.tasks.dueNone') }}</span>
      <span
        v-else-if="dueLabel"
        class="text-xs tabular-nums"
        :class="overdue && !completed ? 'text-warning' : 'text-content-muted'"
      >
        {{ dueLabel }}
      </span>
    </button>
  </div>
  </ItemContextMenu>
  </li>
</template>
