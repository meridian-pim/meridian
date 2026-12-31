<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useQuickSource } from '@/components/shell/quickContext'
import { reactive, computed, provide, nextTick, onUnmounted, ref, watch } from 'vue'
import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isReadonlyCollection, fetchCalendars, type Collection } from '@/api/collections'
import { ApiError, cursorPagination, flattenPages } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  completeTask,
  createTask,
  fetchTasks,
  fetchTaskOrganization,
  patchTask,
  type TaskListQuery,
  type TaskOccurrenceOut,
} from '@/api/tasks'
import { canOverlayEdit } from '@/components/calendar/occurrence'
import { omitNewQuery } from '@/components/shell/createNav'
import { Button } from '@/components/ui/button'
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import RecurrenceScopeDialog from '@/components/tasks/RecurrenceScopeDialog.vue'
import TaskEditPanel from '@/components/tasks/TaskEditPanel.vue'
import TaskFilters from '@/components/tasks/TaskFilters.vue'
import TaskOrganizationBar from '@/components/tasks/TaskOrganizationBar.vue'
import { taskOrganizationKey } from '@/components/tasks/tree'
import TaskList from '@/components/tasks/TaskList.vue'
import {
  applyCompleteOptimistic,
  COMPLETE_HOLD_MS,
  occurrenceRowKey,
  type CompleteVariables,
  type TaskInfiniteData,
} from '@/components/tasks/complete'
import { viewForCreatedTask } from '@/components/tasks/grouping'
import { readTaskSort, writeTaskSort, type TaskSortKey } from '@/components/tasks/sort'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'
import {
  parseTaskSearch,
  serializeTaskSearch,
  taskApiQuery,
  taskListFilters,
  type TaskUrlState,
  type TaskView,
} from '@/components/tasks/urlState'
import { useHotkeys } from '@/composables/useHotkeys'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useOptimisticMutation } from '@/composables/useOptimisticMutation'
import { useToast } from '@/composables/useToast'
import { offlineState } from '@/lib/offlineState'
import { isPlaceholderRefreshing, keepPreviousDataWhen } from '@/lib/query'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const filter = useCalendarFilterStore()
const ui = useUiStore()
const toasts = useToast()
const panelRef = ref<{
  maybeClose: () => Promise<void>
  isDirty: () => boolean
  save: () => Promise<boolean>
  openEdit: () => void
  requestDelete: () => void
  openHistory: () => void
} | null>(null)
const { confirmLeave } = useUnsavedGuard({
  isDirty: () => panelRef.value?.isDirty() ?? false,
  save: async () => panelRef.value?.save() ?? false,
})
const panelIntent = ref<'detail' | 'edit'>('detail')
const selectedOccurrence = ref<TaskOccurrenceOut | null>(null)
const createOpen = ref(false)
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)

const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const urlState = computed(() => parseTaskSearch(route.query))
const orgBar = ref<InstanceType<typeof TaskOrganizationBar> | null>(null)
const taskList = ref<InstanceType<typeof TaskList> | null>(null)
const organization = useQuery({
  queryKey: ['tasks', 'organization'],
  queryFn: ({ signal }) => fetchTaskOrganization(signal),
  retry: false,
})
const links = computed(
  () => new Map(organization.data.value?.links.map((link) => [link.resource_id, link])),
)
const projects = computed(
  () => new Map(organization.data.value?.projects.map((p) => [p.id, p.name])),
)
const queryClient = useQueryClient()
provide(taskOrganizationKey, {
  ready: computed(() => !!organization.data.value),
  drafts: reactive(new Map()),
  async add(item, summary) {
    const id = Number(item.id)
    try {
      await createTask({
        calendar_id: item.collection_id,
        summary,
        organization: {
          parent_id: id,
          parent_revision: item.resource_revision,
          project_id: links.value.get(id)?.project_id ?? null,
        },
      })
      taskList.value?.expand(id)
      toasts.success(t('app.tasks.toast.created'))
      await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
      return true
    } catch (error) {
      toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
      return false
    }
  },
  links,
  projects,
  edit: (item) => orgBar.value?.edit(item),
})
const sortConfig = ref(readTaskSort())

function onSortKeys(keys: TaskSortKey[]): void {
  sortConfig.value = { keys, presetId: null }
  writeTaskSort(sortConfig.value)
}

function onSelectPreset(payload: { keys: TaskSortKey[]; presetId: number }): void {
  sortConfig.value = payload
  writeTaskSort(payload)
}

function replaceState(patch: Partial<TaskUrlState>): void {
  const next: TaskUrlState = { ...urlState.value, ...patch, focusQuickAdd: false }
  void router.replace({ query: serializeTaskSearch(next) })
}

function onView(next: TaskView): void {
  replaceState({
    view: next,
    overdue: next === 'today' || next === 'all' ? urlState.value.overdue : false,
  })
}

function applyTaskFilters(filters: {
  q: string
  calendarIds: number[]
  tags: string[]
  priorities: TaskUrlState['priorities']
  overdue: boolean
  startAfter: string
  startBefore: string
  dueAfter: string
  dueBefore: string
}): void {
  replaceState(filters)
}

const panelOpen = computed({
  get: () => createOpen.value || urlState.value.taskId != null,
  set: (open: boolean) => {
    if (open) return
    createOpen.value = false
    selectedOccurrence.value = null
    if (urlState.value.taskId != null || urlState.value.recurrenceId != null) {
      replaceState({ taskId: null, recurrenceId: null })
    }
  },
})

watch(
  () => !readOnly.value && urlState.value.focusQuickAdd,
  async (focus) => {
    if (!focus) return
    if (!(await confirmLeave())) {
      void router.replace({ query: omitNewQuery(route.query) })
      return
    }
    void router.replace({ query: omitNewQuery(route.query) })
    createOpen.value = true
  },
  { immediate: true },
)

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const calendars = computed(() => calendarsQuery.data.value?.items ?? [])
const collectionsById = computed(() => {
  const map = new Map<number, Collection>()
  for (const item of calendars.value) map.set(item.id, item)
  return map
})
const readonlyIds = computed(() => {
  const ids = new Set<number>()
  for (const item of calendars.value) {
    if (isReadonlyCollection(item)) ids.add(item.id)
  }
  return ids
})

function supportsTodo(item: Collection): boolean {
  return item.supported_components.length === 0 || item.supported_components.includes('VTODO')
}

const todoCalendars = computed(() => calendars.value.filter(supportsTodo))
const visibleTodoIds = computed(() =>
  todoCalendars.value.filter((item) => filter.isVisible(item.id)).map((item) => item.id),
)
const overlayConstrains = computed(() =>
  todoCalendars.value.some((item) => !filter.isVisible(item.id)),
)

const listQueryInput = computed((): TaskListQuery => {
  const base = taskApiQuery(urlState.value)
  if (!overlayConstrains.value) return base
  const allowed = new Set(visibleTodoIds.value)
  const requested = base.calendars ?? visibleTodoIds.value
  return { ...base, calendars: requested.filter((id) => allowed.has(id)) }
})

const listKey = computed(() =>
  queryKeys.tasks.list({
    view: urlState.value.view,
    filters: {
      ...taskListFilters(urlState.value),
      overlay: visibleTodoIds.value,
      request: listQueryInput.value,
    },
  }),
)

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  meta: { syncReplaySafe: true },
  enabled: computed(() => !overlayConstrains.value || visibleTodoIds.value.length > 0),
  queryFn: ({ queryKey, pageParam, signal }) =>
    fetchTasks(
      { ...(queryKey[1].filters?.request as TaskListQuery), cursor: pageParam },
      signal,
      Boolean((queryKey[1].filters?.request as TaskListQuery | undefined)?.project_id),
      { offlineTaskWindow: true },
    ),
  placeholderData: keepPreviousDataWhen((previousQueryKey) => {
    const params = previousQueryKey[1]
    const previous = params as { filters?: { request?: TaskListQuery } } | undefined
    if (previous?.filters?.request?.project_id !== urlState.value.projectId) return false
    return (
      typeof params === 'object' &&
      params !== null &&
      'view' in params &&
      (params as { view?: string }).view === urlState.value.view
    )
  }),
  ...cursorPagination<TaskOccurrenceOut>(),
})

const completedRequested = ref(false)
const completedExpanded = ref(false)
const completedQuery = useInfiniteQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'completed',
      filters: {
        ...taskListFilters(urlState.value),
        overlay: visibleTodoIds.value,
        expanded: true,
        request: { ...listQueryInput.value, view: 'completed' },
      },
    }),
  ),
  enabled: computed(() => completedRequested.value && urlState.value.view === 'all'),
  queryFn: ({ queryKey, pageParam, signal }) =>
    fetchTasks(
      { ...(queryKey[1].filters?.request as TaskListQuery), cursor: pageParam },
      signal,
      Boolean((queryKey[1].filters?.request as TaskListQuery | undefined)?.project_id),
      { offlineTaskWindow: true },
    ),
  ...cursorPagination<TaskOccurrenceOut>(),
})

const heldKeys = ref<Set<string>>(new Set())
const heldSnapshots = ref(new Map<string, TaskOccurrenceOut>())
const holdTimers = new Map<string, ReturnType<typeof setTimeout>>()

function releaseHold(key: string): void {
  const timer = holdTimers.get(key)
  if (timer != null) {
    clearTimeout(timer)
    holdTimers.delete(key)
  }
  if (heldKeys.value.has(key)) {
    const next = new Set(heldKeys.value)
    next.delete(key)
    heldKeys.value = next
  }
  if (heldSnapshots.value.has(key)) {
    const nextSnapshots = new Map(heldSnapshots.value)
    nextSnapshots.delete(key)
    heldSnapshots.value = nextSnapshots
  }
}

function holdCompleted(item: TaskOccurrenceOut): void {
  const key = occurrenceRowKey(item)
  const existing = holdTimers.get(key)
  if (existing != null) clearTimeout(existing)
  const nextKeys = new Set(heldKeys.value)
  nextKeys.add(key)
  heldKeys.value = nextKeys
  const nextSnapshots = new Map(heldSnapshots.value)
  nextSnapshots.set(key, { ...item, status: 'COMPLETED', percent_complete: 100 })
  heldSnapshots.value = nextSnapshots
  holdTimers.set(
    key,
    setTimeout(() => {
      holdTimers.delete(key)
      releaseHold(key)
    }, COMPLETE_HOLD_MS),
  )
}

onUnmounted(() => {
  for (const timer of holdTimers.values()) clearTimeout(timer)
  holdTimers.clear()
})

const fetchedItems = computed(() => flattenPages(listQuery.data.value?.pages))
const completedItems = computed(() => flattenPages(completedQuery.data.value?.pages))
const items = computed(() => {
  if (overlayConstrains.value && visibleTodoIds.value.length === 0) return []
  const fetched = fetchedItems.value.filter((item) => filter.isVisible(item.collection_id))
  const allFetched = urlState.value.view === 'all' ? [...fetched, ...completedItems.value] : fetched
  if (heldKeys.value.size === 0) return allFetched
  const seen = new Set(allFetched.map((item) => occurrenceRowKey(item)))
  const extras: TaskOccurrenceOut[] = []
  for (const key of heldKeys.value) {
    if (seen.has(key)) continue
    const snapshot = heldSnapshots.value.get(key)
    if (!snapshot || !filter.isVisible(snapshot.collection_id)) continue
    const project = urlState.value.projectId
    if (!project || links.value.get(Number(snapshot.id))?.project_id === project)
      extras.push(snapshot)
  }
  return extras.length === 0 ? allFetched : [...allFetched, ...extras]
})
const listError = computed(() => {
  if (!listQuery.isError.value) return null
  const err = listQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})

const hasActiveFilters = computed(() => {
  const state = urlState.value
  return (
    !!state.projectId ||
    overlayConstrains.value ||
    state.calendarIds.length > 0 ||
    state.tags.length > 0 ||
    state.priorities.length > 0 ||
    state.overdue ||
    state.q.length > 0 ||
    state.startAfter !== '' ||
    state.startBefore !== '' ||
    state.dueAfter !== '' ||
    state.dueBefore !== ''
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
  if (!canOverlayEdit(item, collectionsById.value.get(item.collection_id))) return
  let scope = 'all' as CompleteVariables['scope']
  if (item.is_recurring) {
    const chosen = await askRecurrenceScope(Boolean(item.recurrence_id))
    if (!chosen) return
    scope = chosen
  }
  const key = occurrenceRowKey(item)
  if (readOnly.value) return
  if (completed) holdCompleted(item)
  else releaseHold(key)
  const variables: CompleteVariables = {
    id: item.id,
    recurrenceId: item.recurrence_id,
    completed,
    scope,
    etag: item.etag,
  }
  completeMutation.mutate(variables, {
    onSuccess: () => {
      if (!completed) return
      toasts.undo(t('app.tasks.toast.completed'), {
        label: t('common.action.undo'),
        onClick: () => {
          releaseHold(key)
          completeMutation.mutate({ ...variables, completed: false })
        },
      })
    },
    onError: () => {
      releaseHold(key)
    },
    onSettled: () => {
      if (completedRequested.value) void completedQuery.refetch()
    },
  })
}

async function onOpen(
  item: TaskOccurrenceOut,
  intent: 'detail' | 'edit' = 'detail',
): Promise<boolean> {
  if (!(await confirmLeave())) return false
  panelIntent.value = intent
  createOpen.value = false
  selectedOccurrence.value = item
  replaceState({ taskId: item.id, recurrenceId: item.recurrence_id })
  return true
}

async function onContextEdit(item: TaskOccurrenceOut): Promise<void> {
  await onOpen(item, 'edit')
}

async function onContextDelete(item: TaskOccurrenceOut): Promise<void> {
  if (!(await onOpen(item))) return
  await nextTick()
  panelRef.value?.requestDelete()
}

async function onContextHistory(item: TaskOccurrenceOut): Promise<void> {
  if (!(await onOpen(item))) return
  await nextTick()
  panelRef.value?.openHistory()
}

async function openCreate(): Promise<void> {
  if (readOnly.value) return
  if (!(await confirmLeave())) return
  createOpen.value = true
}

function onCreated(payload: { id: number | string; due: string | null }): void {
  createOpen.value = false
  const current = urlState.value.view
  const next = viewForCreatedTask(current, payload.due, new Date())
  replaceState({ view: next, taskId: payload.id, recurrenceId: null })
}

function onFilterTag(tag: string): void {
  const current = urlState.value.tags
  if (current.some((item) => item.toLowerCase() === tag.toLowerCase())) return
  replaceState({ tags: [...current, tag] })
}

useQuickSource(() => ({
  project: urlState.value.projectId,
  calendar:
    urlState.value.calendarIds.length === 1
      ? urlState.value.calendarIds[0]
      : visibleTodoIds.value[0],
}))
useHotkeys({
  today: () => replaceState({ view: 'today' }),
  escape: () => {
    if (!panelOpen.value) return false
    void panelRef.value?.maybeClose()
    return true
  },
})

const selectedWritable = computed(() => {
  const occurrence = selectedOccurrence.value
  if (occurrence) {
    return canOverlayEdit(occurrence, collectionsById.value.get(occurrence.collection_id))
  }
  const match = items.value.find((item) => item.id === urlState.value.taskId)
  if (!match) return true
  return canOverlayEdit(match, collectionsById.value.get(match.collection_id))
})

const listPending = computed(() => listQuery.isPending.value)
const listRefreshing = computed(() => isPlaceholderRefreshing(listQuery))
const listHasMore = computed(() => Boolean(listQuery.hasNextPage.value))
const listLoadingMore = computed(() => listQuery.isFetchingNextPage.value)
const completedError = computed(() => {
  if (!completedQuery.isError.value) return null
  const err = completedQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})

function onCompletedToggled(open: boolean): void {
  completedExpanded.value = open
  if (open && urlState.value.view === 'all') completedRequested.value = true
}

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
    )
      return
    const match = currentItems.find(
      (item) => item.id === id && (item.recurrence_id ?? null) === recurrenceId,
    )
    selectedOccurrence.value = match ?? null
  },
)
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 min-w-0 flex-1 flex-col">
    <ContentToolbar
      class="h-auto min-h-(--toolbar-height) flex-col items-stretch overflow-visible py-2 lg:flex-row lg:items-center"
    >
      <TaskFilters
        class="lg:flex-1"
        :view="urlState.view"
        :calendar-ids="urlState.calendarIds"
        :tags="urlState.tags"
        :priorities="urlState.priorities"
        :overdue="urlState.overdue"
        :q="urlState.q"
        :start-after="urlState.startAfter"
        :start-before="urlState.startBefore"
        :due-after="urlState.dueAfter"
        :due-before="urlState.dueBefore"
        :sort-keys="sortConfig.keys"
        @update:view="onView"
        @apply-filters="applyTaskFilters"
        @update:sort-keys="onSortKeys"
        @select-preset="onSelectPreset"
      />
      <TaskOrganizationBar
        v-if="organization.data.value"
        ref="orgBar"
        :project-id="urlState.projectId"
        :items="items.filter((item) => collectionsById.get(item.collection_id)?.writable)"
        @filter="replaceState({ projectId: $event })"
      />
      <Button
        v-else-if="organization.isError.value"
        variant="ghost"
        size="sm"
        @click="organization.refetch()"
        >{{ t('app.tasks.org.retry') }}</Button
      >
    </ContentToolbar>
    <p
      v-if="offlineState.displayingStale && offlineState.snapshot"
      role="status"
      class="px-4 py-2 text-sm"
    >
      {{
        t('app.shell.sync.stale', {
          time: new Date(offlineState.snapshot.savedAt).toLocaleString(),
        })
      }}
    </p>
    <div class="relative flex min-h-0 min-w-0 flex-1">
      <!-- 让行内绝对定位的读屏文本留在列表滚动区，避免撑高外层 main。 -->
      <div
        class="relative min-h-0 min-w-0 flex-1 overflow-auto overscroll-y-contain"
        role="region"
        :aria-label="t('app.nav.tasks')"
        tabindex="0"
      >
        <TaskList
          ref="taskList"
          :items="items"
          :view="urlState.view"
          :pending="listPending"
          :refreshing="listRefreshing"
          :error-message="listError"
          :readonly-ids="readonlyIds"
          :collections-by-id="collectionsById"
          :overdue-filter="urlState.overdue"
          :has-active-filters="hasActiveFilters"
          :has-more="listHasMore"
          :loading-more="listLoadingMore"
          :completed-loaded="completedQuery.isSuccess.value && !completedQuery.isFetching.value"
          :completed-pending="completedRequested && completedQuery.isPending.value"
          :completed-expanded="completedExpanded"
          :completed-error-message="completedError"
          :completed-has-more="Boolean(completedQuery.hasNextPage.value)"
          :completed-loading-more="completedQuery.isFetchingNextPage.value"
          :held-keys="heldKeys"
          :selected-key="selectedOccurrence ? occurrenceRowKey(selectedOccurrence) : null"
          :sort-keys="sortConfig.keys"
          :tag-limit="ui.listTagLimit"
          @toggle="onToggle"
          @open="onOpen"
          @edit="onContextEdit"
          @delete="onContextDelete"
          @history="onContextHistory"
          @retry="listQuery.refetch()"
          @load-more="listQuery.fetchNextPage()"
          @completed-toggled="onCompletedToggled"
          @completed-load-more="completedQuery.fetchNextPage()"
          @completed-retry="completedQuery.refetch()"
          @empty-action="openCreate"
        />
      </div>
      <TaskEditPanel
        ref="panelRef"
        :project-id="urlState.projectId"
        v-model:open="panelOpen"
        :task-id="createOpen ? null : urlState.taskId"
        :occurrence="createOpen ? null : selectedOccurrence"
        :recurrence-id="createOpen ? null : urlState.recurrenceId"
        :writable="selectedWritable"
        :intent="panelIntent"
        :split="useSplitDetail"
        @created="onCreated"
        @toggle-complete="onToggle"
        @filter-tag="onFilterTag"
      />
    </div>
    <RecurrenceScopeDialog />
  </div>
</template>
