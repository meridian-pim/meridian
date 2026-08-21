<script setup lang="ts">
import { computed, ref } from 'vue'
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
  type TaskCreateIn,
  type TaskOccurrenceOut,
} from '@/api/tasks'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import { DrawerHeader } from '@/components/ui/drawer'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import TaskDetailSummary from '@/components/tasks/TaskDetailSummary.vue'
import {
  buildTaskPatch,
  patchHasWritableFields,
  type TaskPatchDraft,
} from '@/components/tasks/patch'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  taskId: number | null
  occurrence: TaskOccurrenceOut | null
  writable: boolean
  split: boolean
}>()

const emit = defineEmits<{
  close: []
  created: [payload: { id: number; due: string | null }]
}>()

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const historyOpen = ref(false)
const formRef = ref<{
  getDraft: () => Omit<TaskPatchDraft, 'scope'>
  isDirty: () => boolean
} | null>(null)
const yourChanges = ref<{ summary: string; due: string | null; description: string } | null>(null)
const formEpoch = ref(0)

const enabled = computed(() => open.value && props.taskId != null)
const isCreate = computed(() => open.value && props.taskId == null)

const taskQuery = useQuery({
  queryKey: computed(() => queryKeys.tasks.detail(props.taskId ?? 0)),
  queryFn: ({ signal }) => fetchTask(props.taskId as number, signal),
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
  if (!collection) return props.writable
  return !isReadonlyCollection(collection)
})

const taskCollection = computed(() => {
  const current = taskQuery.data.value
  if (!current) return null
  return calendarsQuery.data.value?.items.find((item) => item.id === current.collection_id) ?? null
})

const defaultCalendarId = computed(() => {
  const items = calendarsQuery.data.value?.items ?? []
  return items.find((item) => !isReadonlyCollection(item))?.id ?? null
})

const errorMessage = computed(() => {
  if (!taskQuery.isError.value) return null
  const err = taskQuery.error.value
  return err instanceof Error ? err.message : t('common.error.generic')
})

const task = computed(() => taskQuery.data.value)
const taskPending = computed(() => taskQuery.isPending.value)

function close(): void {
  open.value = false
  historyOpen.value = false
  yourChanges.value = null
  emit('close')
}

async function maybeClose(): Promise<void> {
  if ((taskWritable.value || isCreate.value) && formRef.value?.isDirty()) {
    const ok = await confirm({
      title: t('app.tasks.discard.title'),
      description: t('app.tasks.discard.description'),
      confirmLabel: t('app.tasks.discard.confirm'),
      destructive: true,
    })
    if (!ok) return
  }
  close()
}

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
    if ('skipped' in result) {
      close()
      return
    }
    toasts.success(t('app.tasks.toast.saved'))
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all }),
      props.taskId == null
        ? Promise.resolve()
        : queryClient.invalidateQueries({ queryKey: queryKeys.tasks.detail(props.taskId) }),
    ])
    close()
  },
  onError: (error, draft) => {
    if (error instanceof ApiError && error.isConflict) {
      yourChanges.value = {
        summary: draft.summary,
        due: draft.due,
        description: draft.description,
      }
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
    const scope = await resolveScope(task.is_recurring, props.occurrence?.recurrence_id ?? null)
    if (scope == null) return { cancelled: true as const }
    const id = props.taskId
    await deleteTask(id, {
      scope,
      recurrenceId: props.occurrence?.recurrence_id,
      etag: task.etag,
    })
    return { id, scope }
  },
  onSuccess: async (result) => {
    if (!result || 'cancelled' in result) return
    const id = result.id
    if (result.scope === 'all') {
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

function onOpenChange(next: boolean): void {
  if (next) {
    open.value = true
    return
  }
  void maybeClose()
}

const title = computed(() => {
  if (isCreate.value) return t('app.tasks.createTitle')
  return taskWritable.value ? t('app.tasks.editTitle') : t('app.tasks.editTitleReadonly')
})

const saving = computed(
  () =>
    saveMutation.isPending.value ||
    deleteMutation.isPending.value ||
    createMutation.isPending.value,
)

function onSave(draft: Omit<TaskPatchDraft, 'scope'>): void {
  if (saving.value) return
  if (isCreate.value) {
    createMutation.mutate(draft)
    return
  }
  if (!taskWritable.value) return
  saveMutation.mutate(draft)
}

function draftToCreate(draft: Omit<TaskPatchDraft, 'scope'>): TaskCreateIn {
  const body: TaskCreateIn = {
    calendar_id: draft.calendarId,
    summary: draft.summary.trim(),
  }
  if (draft.due) {
    body.due = draft.due
    body.time_type = 'date'
  }
  if (draft.description.trim()) body.description = draft.description
  if (draft.tags.length > 0) body.categories = draft.tags
  if (draft.rrule) body.rrule = draft.rrule
  if (draft.priority != null) body.priority = draft.priority
  if (draft.reminderDirty) body.reminder_minutes = draft.reminderMinutes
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
    <div class="flex h-full min-h-0 flex-col" :data-testid="isCreate ? 'item-editor' : undefined">
      <DrawerHeader class="flex-row items-center">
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
            @save="onSave"
          />
        </template>
        <ListSkeleton v-else-if="taskPending" :rows="6" />
        <ErrorState v-else-if="errorMessage" :message="errorMessage" @retry="taskQuery.refetch()" />
        <template v-else-if="task">
          <TaskDetailSummary
            :task="task"
            :occurrence="occurrence"
            :collection-name="taskCollection?.name"
          />
          <TaskEditForm
            :key="`${task.id}-${formEpoch}`"
            ref="formRef"
            :task="task"
            :occurrence="occurrence"
            :writable="taskWritable"
            :submitting="saving"
            :your-changes="yourChanges"
            @save="onSave"
            @delete="deleteMutation.mutate"
            @history="historyOpen = true"
          />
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
