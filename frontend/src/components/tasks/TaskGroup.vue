<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { Collection } from '@/api/collections'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { canOverlayEdit } from '@/components/calendar/occurrence'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import TaskRow from '@/components/tasks/TaskRow.vue'
import type { TreeRow } from './tree'
import type { TaskGroup } from '@/components/tasks/grouping'
import { occurrenceRowKey } from '@/components/tasks/complete'
import { addDaysYmd, todayInZone, formatCivilDateLabel } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

const props = withDefaults(
  defineProps<{
    treeRows?: Map<number, TreeRow>
    group: TaskGroup
    showCount?: boolean
    readonlyIds: Set<number>
    collectionsById: Map<number, Collection>
    now?: Date
    selectedKey?: string | null
    tagLimit?: number | null
  }>(),
  { tagLimit: 2, showCount: true },
)

const emit = defineEmits<{
  branch: [id: number]
  completedToggled: [open: boolean]
  toggle: [item: TaskOccurrenceOut, completed: boolean]
  open: [item: TaskOccurrenceOut]
  edit: [item: TaskOccurrenceOut]
  delete: [item: TaskOccurrenceOut]
  history: [item: TaskOccurrenceOut]
}>()

const { t, locale } = useI18n()
const auth = useAuthStore()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const open = ref(!props.group.defaultCollapsed)

watch(
  () => props.group.id,
  () => {
    open.value = !props.group.defaultCollapsed
  },
)

watch(open, (isOpen) => {
  if (props.group.kind === 'completed') emit('completedToggled', isOpen)
})

const label = computed(() => {
  if (props.group.kind === 'overdue') return t('app.tasks.group.overdue')
  if (props.group.kind === 'undated') return t('app.tasks.group.undated')
  if (props.group.kind === 'completed') return t('app.tasks.group.completed')
  const key = props.group.dateKey
  if (!key) return ''
  const today = todayInZone(timeZone.value, props.now)
  const tomorrow = addDaysYmd(today, 1)
  if (key === today) return t('app.tasks.group.today')
  if (key === tomorrow) return t('app.tasks.group.tomorrow')
  return formatCivilDateLabel(key, locale.value, timeZone.value, { weekday: 'short' })
})
</script>

<template>
  <Collapsible v-model:open="open">
    <CollapsibleTrigger as-child>
      <button
        type="button"
        class="bg-surface-sunken text-content-muted sticky top-0 z-sticky flex h-8 w-full items-center gap-2 px-4 text-xs font-medium"
      >
        <ChevronDown
          class="size-3 transition-transform duration-base"
          :class="!open && '-rotate-90'"
        />
        <span>{{ label }}</span>
        <span v-if="showCount" class="tabular-nums">{{ group.items.length }}</span>
      </button>
    </CollapsibleTrigger>
    <CollapsibleContent>
      <ul>
        <TaskRow
          v-for="item in group.items"
          :key="`${item.id}:${item.recurrence_id ?? ''}`"
          :item="item"
          :branch="treeRows?.get(Number(item.id))"
          @branch="emit('branch', Number(item.id))"
          :source-readonly="readonlyIds.has(item.collection_id)"
          :can-overlay-edit="canOverlayEdit(item, collectionsById.get(item.collection_id))"
          :now="now"
          :selected="selectedKey === occurrenceRowKey(item)"
          :tag-limit="tagLimit"
          @toggle="emit('toggle', item, $event)"
          @open="emit('open', item)"
          @edit="emit('edit', item)"
          @delete="emit('delete', item)"
          @history="emit('history', item)"
        />
      </ul>
    </CollapsibleContent>
  </Collapsible>
</template>
