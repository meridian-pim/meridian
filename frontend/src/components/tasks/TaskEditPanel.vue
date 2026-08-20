<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { fetchCalendars, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { fetchTask, patchTask, deleteTask, restoreTaskFromTrash, type TaskOccurrenceOut } from '@/api/tasks'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import HistoryDrawer from '@/components/history/HistoryDrawer.vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from '@/components/ui/drawer'
import { ScrollArea } from '@/components/ui/scroll-area'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import TaskEditForm from '@/components/tasks/TaskEditForm.vue'
import { buildTaskPatch, patchHasWritableFields, type TaskPatchDraft } from '@/components/tasks/patch'
import { askRecurrenceScope } from '@/components/tasks/useRecurrenceScope'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  taskId: number | null
  occurrence: TaskOccurrenceOut | null
  writable: boolean
  presentation: 'side' | 'dialog' | 'drawer'
  weekStart?: number
}>()

const emit = defineEmits<{
  close: []
}>()

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const historyOpen = ref(false)
const formRef = ref<{ getDraft: () => Omit<TaskPatchDraft, 'scope'>; isDirty: () => boolean } | null>(null)
const yourChanges = ref<{ summary: string; due: string | null; description: string } | null>(null)
const formEpoch = ref(0)

const enabled = computed(() => open.value && props.taskId != null)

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
  const collection = calendarsQuery.data.value?.items.find((item) => item.id === current.collection_id)
  if (!collection) return props.writable
  return !isReadonlyCollection(collection)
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
  if (taskWritable.value && formRef.value?.isDirty()) {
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
    await queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all })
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

const title = computed(() =>
  taskWritable.value ? t('app.tasks.editTitle') : t('app.tasks.editTitleReadonly'),
)

const saving = computed(() => saveMutation.isPending.value || deleteMutation.isPending.value)
</script>

<template>
  <aside
    v-if="presentation === 'side' && open"
    class="border-border-subtle bg-surface flex w-96 shrink-0 flex-col border-l"
  >
    <div class="flex h-(--toolbar-height) items-center justify-between px-4">
      <h2 class="text-base font-medium">{{ title }}</h2>
      <button type="button" class="text-content-muted text-sm" @click="() => void maybeClose()">
        {{ t('common.action.close') }}
      </button>
    </div>
    <ScrollArea class="min-h-0 flex-1 px-4 pb-4">
      <ListSkeleton v-if="taskPending" :rows="6" />
      <ErrorState
        v-else-if="errorMessage"
        :message="errorMessage"
        @retry="taskQuery.refetch()"
      />
      <TaskEditForm
        v-else-if="task"
        :key="`${task.id}-${formEpoch}`"
        ref="formRef"
        :task="task"
        :occurrence="occurrence"
        :writable="taskWritable"
        :submitting="saving"
        :week-start="weekStart"
        :your-changes="yourChanges"
        @save="saveMutation.mutate"
        @delete="deleteMutation.mutate"
        @history="historyOpen = true"
      />
    </ScrollArea>
  </aside>

  <Dialog v-else-if="presentation === 'dialog'" :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay max-h-[90dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>{{ title }}</DialogTitle>
        <DialogDescription class="sr-only">{{ title }}</DialogDescription>
      </DialogHeader>
      <ListSkeleton v-if="taskPending" :rows="6" />
      <ErrorState
        v-else-if="errorMessage"
        :message="errorMessage"
        @retry="taskQuery.refetch()"
      />
      <TaskEditForm
        v-else-if="task"
        :key="`${task.id}-${formEpoch}`"
        ref="formRef"
        :task="task"
        :occurrence="occurrence"
        :writable="taskWritable"
        :submitting="saving"
        :week-start="weekStart"
        :your-changes="yourChanges"
        @save="saveMutation.mutate"
        @delete="deleteMutation.mutate"
        @history="historyOpen = true"
      />
    </DialogContent>
  </Dialog>

  <Drawer v-else-if="presentation === 'drawer'" :open="open" @update:open="onOpenChange">
    <DrawerContent class="z-overlay flex max-h-[90dvh] flex-col">
      <DrawerHeader>
        <DrawerTitle>{{ title }}</DrawerTitle>
        <DrawerDescription class="sr-only">{{ title }}</DrawerDescription>
      </DrawerHeader>
      <div class="overflow-y-auto px-4 pb-4">
      <ListSkeleton v-if="taskPending" :rows="6" />
      <ErrorState
        v-else-if="errorMessage"
        :message="errorMessage"
        @retry="taskQuery.refetch()"
      />
      <TaskEditForm
        v-else-if="task"
        :key="`${task.id}-${formEpoch}`"
        ref="formRef"
        :task="task"
        :occurrence="occurrence"
        :writable="taskWritable"
        :submitting="saving"
        :week-start="weekStart"
        :your-changes="yourChanges"
        @save="saveMutation.mutate"
        @delete="deleteMutation.mutate"
        @history="historyOpen = true"
      />
      </div>
    </DrawerContent>
  </Drawer>

  <HistoryDrawer
    v-if="taskId != null"
    v-model:open="historyOpen"
    kind="task"
    :resource-id="taskId"
    @restored="onRestored"
  />
</template>
