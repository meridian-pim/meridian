<script setup lang="ts">
import { computed, inject, ref, shallowRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { SquareCheckBig } from '@lucide/vue'

import type { Collection } from '@/api/collections'
import type { TaskOccurrenceOut } from '@/api/tasks'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import RefreshingFrame from '@/components/common/RefreshingFrame.vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import TaskGroup from '@/components/tasks/TaskGroup.vue'
import { groupTasks } from '@/components/tasks/grouping'
import type { TaskSortKey } from '@/components/tasks/sort'
import type { TaskView } from '@/components/tasks/urlState'
import { dayBoundsIso, todayInZone } from '@/lib/datetime'
import { taskTree, taskOrganizationKey } from './tree'
import { deadlineMs, useTaskClock } from './deadline'
import { useAuthStore } from '@/stores/auth'
import { usePoliteAppend } from '@/composables/usePoliteAppend'

const props = withDefaults(
  defineProps<{
    items: TaskOccurrenceOut[]
    view: TaskView
    pending: boolean
    refreshing: boolean
    errorMessage: string | null
    readonlyIds: Set<number>
    collectionsById: Map<number, Collection>
    overdueFilter: boolean
    hasActiveFilters: boolean
    hasMore: boolean
    loadingMore: boolean
    completedLoaded?: boolean
    completedPending?: boolean
    completedExpanded?: boolean
    completedErrorMessage?: string | null
    completedHasMore?: boolean
    completedLoadingMore?: boolean
    now?: Date
    heldKeys?: ReadonlySet<string>
    selectedKey?: string | null
    sortKeys?: readonly TaskSortKey[]
    tagLimit?: number | null
  }>(),
  { tagLimit: 2 },
)

const emit = defineEmits<{
  toggle: [item: TaskOccurrenceOut, completed: boolean]
  open: [item: TaskOccurrenceOut]
  edit: [item: TaskOccurrenceOut]
  delete: [item: TaskOccurrenceOut]
  history: [item: TaskOccurrenceOut]
  retry: []
  loadMore: []
  emptyAction: []
  completedToggled: [open: boolean]
  completedLoadMore: []
  completedRetry: []
}>()

const { t } = useI18n()

const auth = useAuthStore()
const clock = useTaskClock()
const zone = computed(() => auth.user?.default_tzid ?? 'UTC')
const groupTime = shallowRef(clock.value)
// 只在最近的截止边界和民用日切换时重新排序。负时长由行读取共享时钟。
const nextBoundary = computed(() => {
  const now = groupTime.value
  let next = Date.parse(dayBoundsIso(todayInZone(zone.value, now), zone.value).end)
  for (const item of props.items) {
    const due = deadlineMs(item, zone.value)
    if (due == null) continue
    const boundary = item.is_all_day ? due : due + 1
    if (boundary > now.getTime()) next = Math.min(next, boundary)
  }
  return next
})
watch([clock, zone, () => props.items], ([now, currentZone, items], [, oldZone, oldItems]) => {
  if (currentZone !== oldZone || items !== oldItems) {
    groupTime.value = now
    return
  }
  if (now.getTime() >= nextBoundary.value || now < groupTime.value) groupTime.value = now
})
const flatGroups = computed(() =>
  withCompletedPlaceholder(
    groupTasks(props.items, {
      view: props.view,
      now: props.now ?? groupTime.value,
      timeZone: zone.value,
      overdueFilter: props.overdueFilter,
      heldKeys: props.heldKeys,
      sortKeys: props.sortKeys,
    }),
    props.view,
  ),
)

const organization = inject(taskOrganizationKey, null)
const collapsed = ref(new Set<number>())
const tree = computed(() =>
  taskTree(flatGroups.value, organization?.links.value ?? new Map(), collapsed.value),
)
const groups = computed(() => tree.value.groups)
function toggleBranch(id: number) {
  if (collapsed.value.has(id)) collapsed.value.delete(id)
  else collapsed.value.add(id)
}
defineExpose({ expand: (id: number) => collapsed.value.delete(id) })

function withCompletedPlaceholder(
  groups: ReturnType<typeof groupTasks>,
  view: TaskView,
): ReturnType<typeof groupTasks> {
  if (view !== 'all' || groups.some((group) => group.kind === 'completed')) return groups
  return [
    ...groups,
    { id: 'completed', kind: 'completed', dateKey: null, items: [], defaultCollapsed: true },
  ]
}

const emptyDescription = computed(() => {
  if (props.hasActiveFilters) return t('app.tasks.empty.filtered')
  return t(`app.tasks.empty.${props.view}`)
})
const hasItems = computed(() => groups.value.some((group) => group.items.length > 0))

const appendMessage = usePoliteAppend(
  () => props.items.length,
  () => props.loadingMore,
)

watch(
  () =>
    !hasItems.value && props.hasMore && !props.loadingMore && !props.pending && !props.errorMessage,
  (shouldLoad) => {
    if (shouldLoad) emit('loadMore')
  },
  { immediate: true },
)
</script>

<template>
  <ListSkeleton v-if="pending && items.length === 0" />
  <ErrorState
    v-else-if="errorMessage && items.length === 0"
    :message="errorMessage"
    @retry="emit('retry')"
  />
  <RefreshingFrame v-else :refreshing="refreshing && items.length > 0">
    <ListSkeleton v-if="!hasItems && (hasMore || loadingMore)" :rows="4" />
    <EmptyState
      v-else-if="!hasMore && (groups.length === 0 || !hasItems)"
      :description="emptyDescription"
      :action-label="t('app.tasks.empty.action')"
      :icon="SquareCheckBig"
      kbd="c"
      @action="emit('emptyAction')"
    />
    <p v-if="groups.length > 0" class="sr-only" aria-live="polite">{{ appendMessage }}</p>
    <TaskGroup
      v-for="group in groups"
      :key="group.id"
      :group="group"
      :tree-rows="tree.rows"
      @branch="toggleBranch"
      :show-count="
        group.kind !== 'completed' || view !== 'all' || (completedLoaded && !completedHasMore)
      "
      :readonly-ids="readonlyIds"
      :collections-by-id="collectionsById"
      :now="now"
      :selected-key="selectedKey"
      :tag-limit="tagLimit"
      @toggle="(item, completed) => emit('toggle', item, completed)"
      @open="emit('open', $event)"
      @edit="emit('edit', $event)"
      @delete="emit('delete', $event)"
      @history="emit('history', $event)"
      @completed-toggled="emit('completedToggled', $event)"
    />
    <div
      v-if="completedExpanded && completedPending"
      class="text-content-muted px-4 py-2 text-sm"
      role="status"
    >
      {{ t('common.loading') }}
    </div>
    <ErrorState
      v-if="completedExpanded && completedErrorMessage"
      :message="completedErrorMessage"
      @retry="emit('completedRetry')"
    />
    <div v-if="completedExpanded && completedHasMore" class="flex justify-center py-3">
      <Button
        type="button"
        variant="outline"
        :disabled="completedLoadingMore"
        @click="emit('completedLoadMore')"
      >
        <Spinner v-if="completedLoadingMore" class="size-4" />
        {{ t('common.action.loadMore') }}
      </Button>
    </div>
    <div v-if="hasMore" class="flex justify-center py-4">
      <Button
        type="button"
        variant="outline"
        :disabled="loadingMore"
        :aria-busy="loadingMore"
        @click="emit('loadMore')"
      >
        <Spinner v-if="loadingMore" class="size-4" />
        {{ t('common.action.loadMore') }}
      </Button>
    </div>
  </RefreshingFrame>
</template>
