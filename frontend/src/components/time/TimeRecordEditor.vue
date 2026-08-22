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
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{
  record: TimeRecordOut | null
}>()

const emit = defineEmits<{ close: [] }>()
const { t } = useI18n()
const auth = useAuthStore()
const toasts = useToast()
const queryClient = useQueryClient()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')

const description = ref('')
const startLocal = ref('')
const endLocal = ref('')
const running = ref(false)

watch(
  () => props.record,
  (row) => {
    if (!row) return
    description.value = row.description
    startLocal.value = isoToDateTimeLocal(row.started_at, timeZone.value)
    running.value = row.ended_at == null
    endLocal.value = row.ended_at ? isoToDateTimeLocal(row.ended_at, timeZone.value) : ''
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
    emit('close')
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

async function onDelete(): Promise<void> {
  const ok = await confirm({
    title: t('app.time.editor.deleteTitle'),
    description: t('app.time.editor.deleteBody'),
    confirmLabel: t('app.time.editor.delete'),
    destructive: true,
  })
  if (ok) remove.mutate()
}
</script>

<template>
  <Dialog :open="record != null" @update:open="(open) => !open && emit('close')">
    <DialogContent>
      <DialogHeader>
        <DialogTitle>{{ t('app.time.editor.title') }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('app.time.editor.title') }}</DialogDescription>
      </DialogHeader>
      <form class="flex flex-col gap-3" @submit.prevent="save.mutate()">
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
          <Button type="button" variant="destructive" :disabled="remove.isPending" @click="onDelete">
            {{ t('app.time.editor.delete') }}
          </Button>
          <Button type="submit" :disabled="save.isPending">
            {{ t('app.time.editor.save') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
