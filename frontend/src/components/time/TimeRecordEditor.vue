<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { isApiError } from '@/api/client'
import { deleteTimeRecord, patchTimeRecord, type TimeRecordOut } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { dateTimeLocalToIso, isoToDateTimeLocal } from '@/components/calendar/eventTime'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { confirm } from '@/composables/useConfirm'
import { useUnsavedPrompt } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  record: TimeRecordOut | null
  editing?: boolean
}>()

const emit = defineEmits<{ close: [] }>()
const localEditing = ref(false)
const { t } = useI18n()
const { confirmLeave } = useUnsavedPrompt()
const auth = useAuthStore()
const toasts = useToast()
const queryClient = useQueryClient()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')

const description = ref('')
const startLocal = ref('')
const endLocal = ref('')
const running = ref(false)
const baseline = ref('')

function snapshot(): string {
  return JSON.stringify({
    description: description.value,
    startLocal: startLocal.value,
    endLocal: endLocal.value,
    running: running.value,
  })
}

watch(
  () => [props.record, props.editing] as const,
  ([row, startEditing]) => {
    localEditing.value = startEditing === true
    if (!row) return
    description.value = row.description
    startLocal.value = isoToDateTimeLocal(row.started_at, timeZone.value)
    running.value = row.ended_at == null
    endLocal.value = row.ended_at ? isoToDateTimeLocal(row.ended_at, timeZone.value) : ''
    baseline.value = snapshot()
  },
  { immediate: true },
)

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

const save = useMutation({
  mutationFn: () => {
    const row = props.record
    if (!row) throw new Error('missing')
    return patchTimeRecord(row.id, {
      description: description.value,
      started_at: dateTimeLocalToIso(startLocal.value, timeZone.value),
      ended_at: running.value ? null : dateTimeLocalToIso(endLocal.value, timeZone.value),
    })
  },
  onSuccess: () => {
    invalidate()
    baseline.value = snapshot()
  },
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const remove = useMutation({
  mutationFn: () => {
    const row = props.record
    if (!row) throw new Error('missing')
    return deleteTimeRecord(row.id)
  },
  onSuccess: () => {
    invalidate()
    emit('close')
  },
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const saving = computed(() => save.isPending.value)
const removing = computed(() => remove.isPending.value)

async function onDelete(): Promise<void> {
  const ok = await confirm({
    title: t('app.time.editor.deleteTitle'),
    description: t('app.time.editor.deleteBody'),
    confirmLabel: t('app.time.editor.delete'),
    destructive: true,
  })
  if (ok) remove.mutate()
}

function isDirty(): boolean {
  return props.record != null && localEditing.value && snapshot() !== baseline.value
}

async function persist(): Promise<boolean> {
  if (!props.record || save.isPending.value) return false
  try {
    await save.mutateAsync()
    return true
  } catch {
    return false
  }
}

async function maybeClose(): Promise<boolean> {
  if (!isDirty()) {
    emit('close')
    return true
  }
  const ok = await confirmLeave({ isDirty, save: persist })
  if (ok) emit('close')
  return ok
}

async function onSubmit(): Promise<void> {
  if (await persist()) emit('close')
}

function onDialogOpen(open: boolean): void {
  if (!open) void maybeClose()
}

defineExpose({ maybeClose, isDirty, save: persist })
</script>

<template>
  <Dialog :open="record != null" @update:open="onDialogOpen">
    <DialogContent>
      <DialogHeader>
        <DialogTitle>{{
          localEditing ? t('app.time.editor.title') : t('app.time.editor.details')
        }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('app.time.editor.title') }}</DialogDescription>
      </DialogHeader>
      <div v-if="!localEditing" class="flex flex-col gap-3 text-sm">
        <p class="text-content">{{ description || t('app.time.untitled') }}</p>
        <p class="text-content-muted tabular-nums">{{ startLocal }}</p>
        <p v-if="!running" class="text-content-muted tabular-nums">{{ endLocal }}</p>
        <p v-else class="text-content-muted">{{ t('app.time.editor.running') }}</p>
        <DialogFooter>
          <Button type="button" @click="localEditing = true">{{ t('common.action.edit') }}</Button>
          <Button type="button" variant="destructive" :disabled="removing" @click="onDelete">
            {{ t('app.time.editor.delete') }}
          </Button>
        </DialogFooter>
      </div>
      <form v-else class="flex flex-col gap-3" @submit.prevent="onSubmit">
        <div class="flex flex-col gap-1">
          <Label for="time-desc">{{ t('app.time.editor.description') }}</Label>
          <Input id="time-desc" v-model="description" />
        </div>
        <div class="flex flex-col gap-1">
          <Label for="time-start">{{ t('app.time.editor.start') }}</Label>
          <Input id="time-start" v-model="startLocal" type="datetime-local" />
        </div>
        <label class="text-content flex items-center gap-2 text-sm">
          <input v-model="running" type="checkbox" />
          {{ t('app.time.editor.running') }}
        </label>
        <div v-if="!running" class="flex flex-col gap-1">
          <Label for="time-end">{{ t('app.time.editor.end') }}</Label>
          <Input id="time-end" v-model="endLocal" type="datetime-local" />
        </div>
        <DialogFooter>
          <Button type="button" variant="destructive" :disabled="removing" @click="onDelete">
            {{ t('app.time.editor.delete') }}
          </Button>
          <Button type="submit" :disabled="saving">
            {{ t('app.time.editor.save') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
