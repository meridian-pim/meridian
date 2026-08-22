<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isReadonlyCollection, fetchCalendars, type Collection } from '@/api/collections'
import { firstVisibleWritableCalendarId } from '@/components/calendar/eventCreate'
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
import {
  applyCompleteOptimistic,
  COMPLETE_HOLD_MS,
  occurrenceRowKey,
  type CompleteVariables,
  type TaskInfiniteData,
} from '@/components/tasks/complete'
import { createdTaskVisibleInView, viewForCreatedTask } from '@/components/tasks/grouping'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'
import {
  parseTaskSearch,
  serializeTaskSearch,
  taskApiQuery,
  taskListFilters,
  type TaskUrlState,
  type TaskView,
} from '@/components/tasks/urlState'
import { confirm } from '@/composables/useConfirm'
import { useHotkeys } from '@/composables/useHotkeys'
import { useOptimisticMutation } from '@/composables/useOptimisticMutation'
import { useToast } from '@/composables/useToast'
import { isPlaceholderRefreshing, keepPreviousDataWhen } from '@/lib/query'
import { useCalendarFilterStore } from '@/stores/calendarFilter'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const filter = useCalendarFilterStore()
const toasts = useToast()
const queryClient = useQueryClient()
const quickAddRef = ref<{ focus: () => void; reset: () => void } | null>(null)
const panelRef = ref<{
  maybeClose: () => Promise<void>
  isDirty: () => boolean
  openEdit: () => void
  requestDelete: () => void
  openHistory: () => void
} | null>(null)
const panelIntent = ref<'detail' | 'edit'>('detail')
const selectedOccurrence = ref<TaskOccurrenceOut | null>(null)
const createOpen = ref(false)
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)

const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const urlState = computed(() => parseTaskSearch(route.query))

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

const panelOpen = computed({
  get: () => createOpen.value || urlState.value.taskId != null,
  set: (open: boolean) => {
    if (open) return
    if (createOpen.value) {
      createOpen.value = false
      return
    }
    selectedOccurrence.value = null
    replaceState({ taskId: null, recurrenceId: null })
  },
})

watch(
  () => urlState.value.focusQuickAdd,
  async (focus) => {
    if (!focus) return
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
    filters: { ...taskListFilters(urlState.value), overlay: visibleTodoIds.value },
  }),
)

const listQuery = useInfiniteQuery({
  queryKey: listKey,
  enabled: computed(() => !overlayConstrains.value || visibleTodoIds.value.length > 0),
  queryFn: ({ pageParam, signal }) =>
    fetchTasks({ ...listQueryInput.value, cursor: pageParam }, signal),
  placeholderData: keepPreviousDataWhen((previousQueryKey) => {
    const params = previousQueryKey[1]
    return (
      typeof params === 'object' &&
      params !== null &&
      'view' in params &&
      (params as { view?: string }).view === urlState.value.view
    )
  }),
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
const items = computed(() => {
  if (overlayConstrains.value && visibleTodoIds.value.length === 0) return []
  const fetched = fetchedItems.value.filter((item) => filter.isVisible(item.collection_id))
  if (heldKeys.value.size === 0) return fetched
  const seen = new Set(fetched.map((item) => occurrenceRowKey(item)))
  const extras: TaskOccurrenceOut[] = []
  for (const key of heldKeys.value) {
    if (seen.has(key)) continue
    const snapshot = heldSnapshots.value.get(key)
    if (snapshot && filter.isVisible(snapshot.collection_id)) extras.push(snapshot)
  }
  return extras.length === 0 ? fetched : [...fetched, ...extras]
})
const listError = computed(() => {
  if (!listQuery.isError.value) return null
  const err = listQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})

const hasActiveFilters = computed(() => {
  const state = urlState.value
  return (
    overlayConstrains.value ||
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
  const key = occurrenceRowKey(item)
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
  })
}

async function onOpen(
  item: TaskOccurrenceOut,
  intent: 'detail' | 'edit' = 'detail',
): Promise<void> {
  const currentId = urlState.value.taskId
  const currentRid = urlState.value.recurrenceId
  const switching =
    currentId != null &&
    (currentId !== item.id || (currentRid ?? null) !== (item.recurrence_id ?? null))
  if ((switching || createOpen.value) && panelRef.value?.isDirty()) {
    const ok = await confirm({
      title: t('app.tasks.discard.title'),
      description: t('app.tasks.discard.description'),
      confirmLabel: t('app.tasks.discard.confirm'),
      destructive: true,
    })
    if (!ok) return
  }
  panelIntent.value = intent
  createOpen.value = false
  selectedOccurrence.value = item
  replaceState({ taskId: item.id, recurrenceId: item.recurrence_id })
}

async function onContextEdit(item: TaskOccurrenceOut): Promise<void> {
  await onOpen(item, 'edit')
}

async function onContextDelete(item: TaskOccurrenceOut): Promise<void> {
  await onOpen(item)
  await nextTick()
  panelRef.value?.requestDelete()
}

async function onContextHistory(item: TaskOccurrenceOut): Promise<void> {
  await onOpen(item)
  await nextTick()
  panelRef.value?.openHistory()
}

function openCreate(): void {
  createOpen.value = true
}

function onCreated(payload: { id: number; due: string | null }): void {
  createOpen.value = false
  const current = urlState.value.view
  const next = viewForCreatedTask(current, payload.due, new Date())
  replaceState({ view: next, taskId: payload.id, recurrenceId: null })
}

const createMutation = useMutation({
  mutationFn: (body: TaskCreateIn) => createTask(body),
  onSuccess: async (created, body) => {
    toasts.success(t('app.tasks.toast.created'))
    quickAddRef.value?.reset()
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
    const current = urlState.value.view
    const due = body.due ?? null
    const now = new Date()
    const next = viewForCreatedTask(current, due, now)
    if (next !== current || !createdTaskVisibleInView(next, due, now)) {
      replaceState({ view: next, taskId: created.id, recurrenceId: null })
    }
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function onQuickAdd(payload: {
  summary: string
  tags: string[]
  due: string | null
  calendarId: number
}): void {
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

function onFilterTag(tag: string): void {
  const current = urlState.value.tags
  if (current.some((item) => item.toLowerCase() === tag.toLowerCase())) return
  replaceState({ tags: [...current, tag] })
}

const preferredCalendarId = computed(() => {
  const fromUrl = urlState.value.calendarIds[0]
  if (fromUrl != null && filter.isVisible(fromUrl)) return fromUrl
  return firstVisibleWritableCalendarId(
    calendars.value.filter((item) => !isReadonlyCollection(item) && supportsTodo(item)).map((item) => item.id),
    (id) => filter.isVisible(id),
  )
})

useHotkeys({
  create: () => openCreate(),
  today: () => replaceState({ view: 'today' }),
  escape: () => {
    if (!panelOpen.value) return false
    void panelRef.value?.maybeClose()
    return true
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
const listRefreshing = computed(() => isPlaceholderRefreshing(listQuery))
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
    <ContentToolbar class="h-auto min-h-(--toolbar-height) flex-col items-stretch overflow-visible py-2">
      <TaskFilters
        :view="urlState.view"
        :calendar-ids="urlState.calendarIds"
        :tags="urlState.tags"
        :priorities="urlState.priorities"
        :overdue="urlState.overdue"
        @update:view="onView"
        @update:calendar-ids="replaceState({ calendarIds: $event })"
        @update:tags="replaceState({ tags: $event })"
        @update:priorities="replaceState({ priorities: $event })"
        @update:overdue="replaceState({ overdue: $event })"
      />
    </ContentToolbar>
    <div class="relative flex min-h-0 min-w-0 flex-1">
      <div class="flex min-h-0 min-w-0 flex-1 flex-col">
        <TaskQuickAdd
          ref="quickAddRef"
          class="bg-surface shrink-0"
          :calendars="calendars"
          :submitting="creating"
          :preferred-calendar-id="preferredCalendarId"
          @submit="onQuickAdd"
        />
        <div class="min-h-0 flex-1 overflow-auto">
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
            :held-keys="heldKeys"
            :selected-key="selectedOccurrence ? occurrenceRowKey(selectedOccurrence) : null"
            @toggle="onToggle"
            @open="onOpen"
            @edit="onContextEdit"
            @delete="onContextDelete"
            @history="onContextHistory"
            @retry="listQuery.refetch()"
            @load-more="listQuery.fetchNextPage()"
            @empty-action="openCreate"
          />
        </div>
      </div>
      <TaskEditPanel
        ref="panelRef"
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
