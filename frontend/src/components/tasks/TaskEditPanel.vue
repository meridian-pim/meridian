<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { fetchCalendars, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import {
  fetchTask,
  patchTask,
  deleteTask,
  restoreTaskFromTrash,
  createTask,
  clearTaskOverlay,
  type TaskCreateIn,
  type TaskOccurrenceOut,
  type TaskOut,
} from '@/api/tasks'
import { canOverlayEdit, isOverlayAddId } from '@/components/calendar/occurrence'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import OverlayInfoSheet from '@/components/overlay/OverlayInfoSheet.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { DrawerHeader } from '@/components/ui/drawer'
import { useUnsavedPrompt } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import TaskDetailSummary from '@/components/tasks/TaskDetailSummary.vue'
import { isTaskCompleted } from '@/components/tasks/grouping'
import {
  buildTaskPatch,
  patchHasWritableFields,
  type TaskPatchDraft,
} from '@/components/tasks/patch'
import { taskDateValueForPatch } from '@/components/tasks/dates'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    taskId: number | string | null
    occurrence: TaskOccurrenceOut | null
    writable: boolean
    split: boolean
    recurrenceId?: string | null
    intent?: 'detail' | 'edit'
    createDefaults?: {
      allDay: boolean
      dtstart: string | null
      due: string | null
      tzid: string
    } | null
  }>(),
  { recurrenceId: null, intent: 'detail', createDefaults: null },
)

const emit = defineEmits<{
  close: []
  created: [payload: { id: number | string; due: string | null }]
  filterTag: [tag: string]
  toggleComplete: [item: TaskOccurrenceOut, completed: boolean]
}>()

const { t } = useI18n()
const { confirmLeave } = useUnsavedPrompt()
const toasts = useToast()
const queryClient = useQueryClient()
const historyOpen = ref(false)
const editing = ref(false)
const overlaySheetOpen = ref(false)

watch(
  () => [open.value, props.taskId, props.intent] as const,
  () => {
    editing.value = props.intent === 'edit'
  },
)
const formRef = ref<{
  getDraft: () => Omit<TaskPatchDraft, 'scope'>
  isDirty: () => boolean
} | null>(null)
const yourChanges = ref<Omit<TaskPatchDraft, 'scope'> | null>(null)
const formEpoch = ref(0)

const enabled = computed(() => open.value && props.taskId != null)
const isCreate = computed(() => open.value && props.taskId == null)

const taskQuery = useQuery({
  queryKey: computed(() => queryKeys.tasks.detail(props.taskId ?? 0)),
  queryFn: ({ queryKey, signal }) => fetchTask(queryKey[1], signal),
  meta: { syncReplaySafe: true },
  enabled,
})

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const taskWritable = computed(() => {
  const current = taskQuery.data.value
  if (!current) return props.writable
  const collection = calendarsQuery.data.value?.items.find(
    (item) => item.id === current.collection_id,
  )
  const occ = props.occurrence ?? occurrenceFromTask(current)
  return canOverlayEdit(occ, collection)
})

const taskCollection = computed(() => {
  const current = taskQuery.data.value
  if (!current) return null
  return calendarsQuery.data.value?.items.find((item) => item.id === current.collection_id) ?? null
})

const defaultCalendarId = computed(() => {
  const items = calendarsQuery.data.value?.items ?? []
  return (
    items.find(
      (item) =>
        !isReadonlyCollection(item) &&
        (item.supported_components.length === 0 || item.supported_components.includes('VTODO')),
    )?.id ?? null
  )
})

const errorMessage = computed(() => {
  if (!taskQuery.isError.value) return null
  const err = taskQuery.error.value
  return err instanceof Error ? err.message : t('common.error.generic')
})

const task = computed(() => taskQuery.data.value)
const taskPending = computed(() => taskQuery.isPending.value)
const instanceRid = computed(() => props.occurrence?.recurrence_id ?? props.recurrenceId ?? null)

function occurrenceFromTask(current: TaskOut): TaskOccurrenceOut {
  return {
    id: current.id,
    uid: current.uid,
    collection_id: current.collection_id,
    recurrence_id: instanceRid.value,
    etag: current.etag,
    status: current.status,
    percent_complete: current.percent_complete,
    is_recurring: current.is_recurring,
    due: current.due,
    summary: current.summary,
    tags: current.tags,
    time_type: current.time_type,
    is_all_day: current.time_type === 'date',
    tzid: current.tzid,
    undated: current.undated,
    instance_start: current.dtstart,
    instance_end: current.dtend,
    has_alarms: current.alarm_complexity !== 'none' || current.reminder_minutes != null,
    location: current.location,
    priority: current.priority,
    collection_name: null,
    collection_color: null,
    overlay: props.occurrence?.overlay ?? 'none',
    overlay_hidden: props.occurrence?.overlay_hidden === true,
  }
}

const headerOccurrence = computed((): TaskOccurrenceOut | null => {
  if (props.occurrence) return props.occurrence
  const current = task.value
  return current ? occurrenceFromTask(current) : null
})

const headerCompleted = computed(() =>
  headerOccurrence.value ? isTaskCompleted(headerOccurrence.value) : false,
)

function onHeaderComplete(value: boolean | 'indeterminate'): void {
  if (value === 'indeterminate') return
  const item = headerOccurrence.value
  if (!item) return
  emit('toggleComplete', item, value)
}

function close(): void {
  open.value = false
  historyOpen.value = false
  yourChanges.value = null
  emit('close')
}

async function maybeClose(): Promise<void> {
  if (!isCreate.value && !taskWritable.value) {
    close()
    return
  }
  if (!(await confirmLeave({ isDirty, save }))) return
  close()
}

function isDirty(): boolean {
  if (!isCreate.value && !taskWritable.value) return false
  return formRef.value?.isDirty() ?? false
}

function openEdit(): void {
  if (!taskWritable.value) return
  editing.value = true
}

function requestDelete(): void {
  if (!taskWritable.value) return
  deleteMutation.mutate()
}

async function openHistory(): Promise<void> {
  if (!(await confirmLeave({ isDirty, save }))) return
  historyOpen.value = true
}

defineExpose({ maybeClose, isDirty, save, openEdit, requestDelete, openHistory })

async function resolveScope(isRecurring: boolean, recurrenceId: string | null) {
  if (!isRecurring) return 'all' as const
  return askRecurrenceScope(Boolean(recurrenceId))
}

const saveMutation = useMutation({
  mutationFn: async (draft: Omit<TaskPatchDraft, 'scope'>) => {
    const task = taskQuery.data.value
    if (!task || props.taskId == null) throw new Error('missing task')
    const scope = await resolveScope(task.is_recurring, draft.recurrenceId)
    if (scope == null) return null
    const body = buildTaskPatch({ ...draft, scope })
    if (!patchHasWritableFields(body)) return { skipped: true as const }
    return patchTask(props.taskId, body, task.etag)
  },
  onSuccess: async (result) => {
    if (result == null) return
    if ('skipped' in result) return
    toasts.success(t('app.tasks.toast.saved'))
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all }),
      props.taskId == null
        ? Promise.resolve()
        : queryClient.invalidateQueries({ queryKey: queryKeys.tasks.detail(props.taskId) }),
    ])
  },
  onError: (error, draft) => {
    if (error instanceof ApiError && error.isConflict) {
      yourChanges.value = { ...draft, tags: [...draft.tags] }
      toasts.conflict(t('common.error.conflict'), {
        label: t('common.action.reload'),
        onClick: () => {
          void taskQuery.refetch().then(() => {
            formEpoch.value += 1
          })
        },
      })
      return
    }
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

const deleteMutation = useMutation({
  mutationFn: async () => {
    const task = taskQuery.data.value
    if (!task || props.taskId == null) throw new Error('missing task')
    const recurrenceId = instanceRid.value
    const scope = await resolveScope(task.is_recurring, recurrenceId)
    if (scope == null) return { cancelled: true as const }
    const id = props.taskId
    await deleteTask(id, {
      scope,
      recurrenceId,
      etag: task.etag,
    })
    return { id, scope }
  },
  onSuccess: async (result) => {
    if (!result || 'cancelled' in result) return
    const id = result.id
    const overlayAdd = headerOccurrence.value?.overlay === 'add'
    const overlayHide =
      !overlayAdd && taskCollection.value != null && isReadonlyCollection(taskCollection.value)
    if (overlayAdd) {
      toasts.success(t('app.tasks.toast.overlayCleared'))
    } else if (overlayHide) {
      toasts.success(t('app.tasks.toast.overlayHidden'))
    } else if (result.scope === 'all') {
      toasts.undo(t('app.tasks.toast.deleted'), {
        label: t('common.action.undo'),
        onClick: () => {
          void restoreTaskFromTrash(id).then(async () => {
            toasts.success(t('app.tasks.toast.restored'))
            await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
          })
        },
      })
    } else {
      toasts.success(t('app.tasks.toast.deleted'))
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
    queryClient.removeQueries({ queryKey: queryKeys.tasks.detail(id) })
    close()
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function onRestored(): void {
  historyOpen.value = false
  void queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
  void taskQuery.refetch()
}

const showClearOverlay = computed(() => {
  const occ = headerOccurrence.value
  if (!occ) return false
  return occ.overlay !== 'none' || occ.overlay_hidden === true
})

const overlayKind = computed(() => headerOccurrence.value?.overlay ?? 'none')
const overlayBadge = computed(() => {
  const occ = headerOccurrence.value
  if (!occ) return ''
  if (occ.overlay_hidden || occ.overlay === 'hide') return t('app.tasks.overlayBadgeHidden')
  if (occ.overlay === 'add') return t('app.tasks.overlayBadgeAdd')
  if (occ.overlay === 'patch') return t('app.tasks.overlayBadge')
  return ''
})

const STATUS_I18N = {
  'NEEDS-ACTION': 'needsAction',
  'IN-PROCESS': 'inProcess',
  COMPLETED: 'completed',
  CANCELLED: 'cancelled',
} as const

function taskStatusLabel(status: string | null | undefined): string | null {
  if (!status) return null
  const key = STATUS_I18N[status.toUpperCase() as keyof typeof STATUS_I18N]
  return key ? t(`app.tasks.status.${key}`) : status
}

const showOverlayEditHint = computed(() => {
  if (isCreate.value || !taskWritable.value) return false
  const occ = headerOccurrence.value
  if (!canOverlayEdit(occ, taskCollection.value ?? undefined)) return false
  if (occ && (occ.overlay === 'add' || isOverlayAddId(occ.id))) return true
  return taskCollection.value != null && isReadonlyCollection(taskCollection.value)
})

const clearOverlayMutation = useMutation({
  mutationFn: async () => {
    if (props.taskId == null) throw new Error('missing task')
    await clearTaskOverlay(props.taskId)
  },
  onSuccess: async () => {
    overlaySheetOpen.value = false
    toasts.success(t('app.tasks.toast.overlayCleared'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
    if (props.taskId != null) {
      queryClient.removeQueries({ queryKey: queryKeys.tasks.detail(props.taskId) })
    }
    close()
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function onOpenChange(next: boolean): void {
  if (next) {
    open.value = true
    return
  }
  void maybeClose()
}

const showingForm = computed(() => isCreate.value || editing.value)

const title = computed(() => {
  if (isCreate.value) return t('app.tasks.createTitle')
  if (editing.value && taskWritable.value) return t('app.tasks.editTitle')
  return t('app.tasks.editTitleReadonly')
})

const saving = computed(
  () =>
    saveMutation.isPending.value ||
    deleteMutation.isPending.value ||
    createMutation.isPending.value ||
    clearOverlayMutation.isPending.value,
)

async function save(): Promise<boolean> {
  const draft = formRef.value?.getDraft()
  if (!draft || saving.value) return false
  try {
    if (isCreate.value) {
      await createMutation.mutateAsync(draft)
      return true
    }
    if (!taskWritable.value) return false
    const result = await saveMutation.mutateAsync(draft)
    return result != null
  } catch {
    return false
  }
}

async function onSave(): Promise<void> {
  const creating = isCreate.value
  if (!(await save())) return
  if (!creating) close()
}

function draftToCreate(draft: Omit<TaskPatchDraft, 'scope'>): TaskCreateIn {
  const body: TaskCreateIn = {
    calendar_id: draft.calendarId,
    summary: draft.summary.trim(),
  }
  const tzid = draft.tzid || 'UTC'
  const hasDates = Boolean(draft.dtstart || draft.due)
  if (hasDates) {
    body.time_type = draft.allDay ? 'date' : 'zoned'
    if (draft.dtstart) body.dtstart = taskDateValueForPatch(draft.dtstart, draft.allDay, tzid)
    if (draft.due) body.due = taskDateValueForPatch(draft.due, draft.allDay, tzid)
    if (!draft.allDay) body.tzid = draft.tzid
  }
  if (draft.description.trim()) body.description = draft.description
  if (draft.tags.length > 0) body.categories = draft.tags
  if (draft.rrule) body.rrule = draft.rrule
  if (draft.priority != null) body.priority = draft.priority
  if ((draft.percentComplete ?? 0) !== 0) body.percent_complete = draft.percentComplete
  if (draft.reminderDirty) body.alarms = draft.alarms
  return body
}

const createMutation = useMutation({
  mutationFn: async (draft: Omit<TaskPatchDraft, 'scope'>) => {
    const created = await createTask(draftToCreate(draft))
    return { id: created.id, due: draft.due }
  },
  onSuccess: async (result) => {
    toasts.success(t('app.tasks.toast.created'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
    emit('created', result)
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})
</script>

<template>
  <ResponsiveDetailPanel
    :open="open"
    :split="split"
    :aria-label="title"
    @update:open="onOpenChange"
  >
    <div
      class="flex h-full min-h-0 flex-col"
      :data-testid="showingForm ? 'item-editor' : undefined"
    >
      <DrawerHeader class="flex-row items-center">
        <Checkbox
          v-if="!isCreate && taskWritable && headerOccurrence"
          :model-value="headerCompleted"
          :aria-label="headerCompleted ? t('app.tasks.incomplete') : t('app.tasks.complete')"
          @update:model-value="onHeaderComplete"
        />
        <h2 class="text-foreground font-semibold">{{ title }}</h2>
        <button
          type="button"
          class="text-content-muted ml-auto text-sm"
          @click="() => void maybeClose()"
        >
          {{ t('common.action.close') }}
        </button>
      </DrawerHeader>
      <div class="min-h-0 flex-1 overflow-y-auto px-4 pb-4">
        <template v-if="isCreate">
          <TaskEditForm
            ref="formRef"
            mode="create"
            :writable="true"
            :submitting="saving"
            :default-calendar-id="defaultCalendarId"
            :create-defaults="createDefaults"
            @save="onSave"
          />
        </template>
        <ListSkeleton v-else-if="taskPending" :rows="6" />
        <ErrorState v-else-if="errorMessage" :message="errorMessage" @retry="taskQuery.refetch()" />
        <template v-else-if="task">
          <div
            v-if="showClearOverlay"
            class="mb-3 flex flex-wrap items-center gap-2 text-sm"
            data-testid="overlay-badge"
          >
            <button
              type="button"
              class="text-content underline-offset-2 hover:underline"
              data-testid="overlay-layer"
              @click="overlaySheetOpen = true"
            >
              {{ t('app.tasks.overlayLayer') }}
            </button>
            <span v-if="overlayBadge" class="text-content-muted">{{ overlayBadge }}</span>
          </div>
          <OverlayInfoSheet
            v-model:open="overlaySheetOpen"
            i18n-prefix="app.tasks"
            :overlay="overlayKind"
            :overlay-hidden="headerOccurrence?.overlay_hidden === true"
            :current="{
              summary: task.summary,
              location: task.location,
              status: taskStatusLabel(task.status),
              description: task.description,
            }"
            :raw-data="task.raw_data"
            :pending="clearOverlayMutation.isPending.value"
            @clear-overlay="clearOverlayMutation.mutate"
          />
          <TaskEditForm
            v-if="showingForm"
            :key="`${task.id}-${formEpoch}`"
            ref="formRef"
            :task="task"
            :occurrence="occurrence"
            :recurrence-id="recurrenceId"
            :writable="taskWritable"
            :submitting="saving"
            :your-changes="yourChanges"
            :default-calendar-id="defaultCalendarId"
            :show-overlay-edit-hint="showOverlayEditHint"
            @save="onSave"
            @delete="deleteMutation.mutate"
            @history="() => void openHistory()"
          />
          <template v-else>
            <TaskDetailSummary
              :task="task"
              :occurrence="occurrence"
              :collection-name="taskCollection?.name"
              @filter-tag="emit('filterTag', $event)"
            />
            <div class="mt-4 flex flex-wrap gap-2">
              <Button type="button" :disabled="!taskWritable" @click="editing = true">
                {{ t('common.action.edit') }}
              </Button>
              <Button type="button" variant="ghost" @click="() => void openHistory()">
                {{ t('common.action.history') }}
              </Button>
              <Button
                type="button"
                variant="destructive"
                :disabled="!taskWritable"
                @click="deleteMutation.mutate"
              >
                {{ t('common.action.delete') }}
              </Button>
            </div>
          </template>
        </template>
      </div>
    </div>
  </ResponsiveDetailPanel>

  <HistoryDrawer
    v-if="taskId != null"
    v-model:open="historyOpen"
    kind="task"
    :resource-id="taskId"
    @restored="onRestored"
  />
</template>
