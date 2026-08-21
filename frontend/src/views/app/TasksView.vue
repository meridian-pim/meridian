<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isReadonlyCollection, fetchCalendars } from '@/api/collections'
import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  completeTask,
  createTask,
  fetchTasks,
  patchTask,
  type TaskCreateIn,
  type TaskListQuery,
  type TaskOccurrenceOut,
} from '@/api/tasks'
import { omitNewQuery } from '@/components/shell/createNav'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import RecurrenceScopeDialog from '@/components/tasks/RecurrenceScopeDialog.vue'
import TaskEditPanel from '@/components/tasks/TaskEditPanel.vue'
import TaskFilters from '@/components/tasks/TaskFilters.vue'
import TaskList from '@/components/tasks/TaskList.vue'
import TaskQuickAdd from '@/components/tasks/TaskQuickAdd.vue'
import { applyCompleteOptimistic, type CompleteVariables, type TaskInfiniteData } from '@/components/tasks/complete'
import { overdueWindowStart } from '@/components/tasks/dates'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'
import {
  parseTaskSearch,
  serializeTaskSearch,
  taskApiQuery,
  taskListFilters,
  type TaskUrlState,
} from '@/components/tasks/urlState'
import { useHotkeys } from '@/composables/useHotkeys'
import { useOptimisticMutation } from '@/composables/useOptimisticMutation'
import { useToast } from '@/composables/useToast'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const ui = useUiStore()
const toasts = useToast()
const queryClient = useQueryClient()
const quickAddRef = ref<{ focus: () => void } | null>(null)
const selectedOccurrence = ref<TaskOccurrenceOut | null>(null)
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)

const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const urlState = computed(() => parseTaskSearch(route.query))

function replaceState(patch: Partial<TaskUrlState>): void {
  const next: TaskUrlState = { ...urlState.value, ...patch, focusQuickAdd: false }
  void router.replace({ query: serializeTaskSearch(next) })
}

const panelOpen = computed({
  get: () => urlState.value.taskId != null,
  set: (open: boolean) => {
    if (!open) {
      selectedOccurrence.value = null
      replaceState({ taskId: null, recurrenceId: null })
    }
  },
})

watch(
  () => urlState.value.focusQuickAdd,
  async (focus) => {
    if (!focus) return
    void router.replace({ query: omitNewQuery(route.query) })
    await nextTick()
    quickAddRef.value?.focus()
  },
  { immediate: true },
)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const calendars = computed(() => calendarsQuery.data.value?.items ?? [])
const readonlyIds = computed(() => {
  const ids = new Set<number>()
  for (const item of calendars.value) {
    if (isReadonlyCollection(item)) ids.add(item.id)
  }
  return ids
})

const listQueryInput = computed((): TaskListQuery => {
  const state = urlState.value
  const query: TaskListQuery = { ...taskApiQuery(state) }
  if (state.view !== 'completed' && (state.view === 'today' || state.view === 'all' || state.overdue)) {
    query.start = overdueWindowStart()
  }
  return query
})

const listKey = computed(() =>
  queryKeys.tasks.list({ view: urlState.value.view, filters: taskListFilters(urlState.value) }),
)

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  queryFn: ({ pageParam, signal }) => fetchTasks({ ...listQueryInput.value, cursor: pageParam }, signal),
  placeholderData: keepPreviousData,
  ...cursorPagination<TaskOccurrenceOut>(),
})

const items = computed(() => flattenPages(listQuery.data.value?.pages))
const listError = computed(() => {
  if (!listQuery.isError.value) return null
  const err = listQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})

const hasActiveFilters = computed(() => {
  const state = urlState.value
  return (
    state.calendarIds.length > 0 ||
    state.tags.length > 0 ||
    state.priorities.length > 0 ||
    state.overdue
  )
})

const completeMutation = useOptimisticMutation<unknown, CompleteVariables, TaskInfiniteData>({
  mutationFn: async (variables) => {
    if (variables.completed) {
      return completeTask(variables.id, {
        scope: variables.scope,
        recurrenceId: variables.recurrenceId,
        etag: variables.etag,
      })
    }
    return patchTask(
      variables.id,
      {
        status: 'NEEDS-ACTION',
        percent_complete: 0,
        completed: null,
        scope: variables.scope,
        recurrence_id: variables.recurrenceId,
      },
      variables.etag,
    )
  },
  queryKey: listKey,
  updater: applyCompleteOptimistic,
})

async function onToggle(item: TaskOccurrenceOut, completed: boolean): Promise<void> {
  if (readonlyIds.value.has(item.collection_id)) return
  let scope = 'all' as CompleteVariables['scope']
  if (item.is_recurring) {
    const chosen = await askRecurrenceScope(Boolean(item.recurrence_id))
    if (!chosen) return
    scope = chosen
  }
  completeMutation.mutate({
    id: item.id,
    recurrenceId: item.recurrence_id,
    completed,
    scope,
    etag: item.etag,
  })
}

function onOpen(item: TaskOccurrenceOut): void {
  selectedOccurrence.value = item
  replaceState({ taskId: item.id, recurrenceId: item.recurrence_id })
}

function focusQuickAdd(): void {
  quickAddRef.value?.focus()
}

const createMutation = useMutation({
  mutationFn: (body: TaskCreateIn) => createTask(body),
  onSuccess: async () => {
    toasts.success(t('app.tasks.toast.created'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function onQuickAdd(payload: { summary: string; tags: string[]; due: string | null; calendarId: number }): void {
  const body: TaskCreateIn = {
    calendar_id: payload.calendarId,
    summary: payload.summary,
  }
  if (payload.due) {
    body.due = payload.due
    body.time_type = 'date'
  }
  if (payload.tags.length > 0) body.categories = payload.tags
  createMutation.mutate(body)
}

useHotkeys({
  create: () => focusQuickAdd(),
  today: () => replaceState({ view: 'today' }),
  escape: () => {
    if (panelOpen.value) {
      panelOpen.value = false
      return
    }
    ui.closeCommandPalette()
  },
})

const selectedWritable = computed(() => {
  const occurrence = selectedOccurrence.value
  const id = occurrence?.collection_id
  if (id == null) {
    const match = items.value.find((item) => item.id === urlState.value.taskId)
    if (!match) return true
    return !readonlyIds.value.has(match.collection_id)
  }
  return !readonlyIds.value.has(id)
})

const listPending = computed(() => listQuery.isPending.value)
const listRefreshing = computed(() => listQuery.isFetching.value && !listQuery.isPending.value)
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)
const creating = computed(() => createMutation.isPending.value)

watch(
  () => [urlState.value.taskId, urlState.value.recurrenceId, items.value] as const,
  ([id, recurrenceId, currentItems]) => {
    if (id == null) {
      selectedOccurrence.value = null
      return
    }
    if (
      selectedOccurrence.value?.id === id &&
      (selectedOccurrence.value.recurrence_id ?? null) === recurrenceId
    ) return
    const match = currentItems.find(
      (item) => item.id === id && (item.recurrence_id ?? null) === recurrenceId,
    )
    if (match) selectedOccurrence.value = match
  },
)
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 min-w-0 flex-1 flex-col">
    <ContentToolbar>
      <TaskFilters
        :view="urlState.view"
        :calendar-ids="urlState.calendarIds"
        :tags="urlState.tags"
        :priorities="urlState.priorities"
        :overdue="urlState.overdue"
        @update:view="replaceState({ view: $event })"
        @update:calendar-ids="replaceState({ calendarIds: $event })"
        @update:tags="replaceState({ tags: $event })"
        @update:priorities="replaceState({ priorities: $event })"
        @update:overdue="replaceState({ overdue: $event })"
      />
    </ContentToolbar>
    <div class="flex min-h-0 min-w-0 flex-1">
      <div class="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto">
        <TaskQuickAdd
          ref="quickAddRef"
          :calendars="calendars"
          :submitting="creating"
          @submit="onQuickAdd"
        />
        <TaskList
          :items="items"
          :view="urlState.view"
          :pending="listPending"
          :refreshing="listRefreshing"
          :error-message="listError"
          :readonly-ids="readonlyIds"
          :overdue-filter="urlState.overdue"
          :has-active-filters="hasActiveFilters"
          :has-more="listHasMore"
          :loading-more="listLoadingMore"
          @toggle="onToggle"
          @open="onOpen"
          @retry="listQuery.refetch()"
          @load-more="listQuery.fetchNextPage()"
          @empty-action="focusQuickAdd"
        />
      </div>
      <TaskEditPanel
        v-model:open="panelOpen"
        :task-id="urlState.taskId"
        :occurrence="selectedOccurrence"
        :writable="selectedWritable"
        :split="useSplitDetail"
      />
    </div>
    <RecurrenceScopeDialog />
  </div>
</template>
