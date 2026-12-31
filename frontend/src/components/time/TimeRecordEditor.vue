<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import ProjectPicker from '@/components/tasks/ProjectPicker.vue'
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import TimerActions from './TimerActions.vue'
import { isApiError } from '@/api/client'
import {
  createTimeRecord,
  deleteTimeRecord,
  patchTimeRecord,
  type GoalPolarity,
  type TimeRecordOut,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { dateTimeLocalToIso, isoToDateTimeLocal } from '@/components/calendar/eventTime'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import { Button } from '@/components/ui/button'
import { DrawerHeader } from '@/components/ui/drawer'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { confirm } from '@/composables/useConfirm'
import { useUnsavedPrompt } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { formatDateTimeLabel } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'

type PolarityChoice = '' | GoalPolarity

const props = defineProps<{
  record: TimeRecordOut | null
  draft: { started_at: string; ended_at: string | null } | null
  editing?: boolean
  split: boolean
}>()

const emit = defineEmits<{ close: [] }>()
const localEditing = ref(false)
const { t, locale } = useI18n()
const { format } = useTimeDuration()
const { confirmLeave } = useUnsavedPrompt()
const auth = useAuthStore()
const toasts = useToast()
const queryClient = useQueryClient()
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const isCreate = computed(() => props.draft != null && props.record == null)
const open = computed(() => props.record != null || props.draft != null)
const showingForm = computed(() => isCreate.value || localEditing.value)
const title = computed(() => {
  if (isCreate.value) return t('app.time.editor.create')
  return localEditing.value ? t('app.time.editor.title') : t('app.time.editor.details')
})

const projectId = ref<number | null>(null)
const description = ref('')
const startLocal = ref('')
const endLocal = ref('')
const running = ref(false)
const goalPolarity = ref<PolarityChoice>('')
const countdownEnabled = ref(false)
const targetMinutes = ref(25)
const baseline = ref('')

function snapshot(): string {
  return JSON.stringify({
    description: description.value,
    startLocal: startLocal.value,
    endLocal: endLocal.value,
    running: running.value,
    goalPolarity: goalPolarity.value,
    countdownEnabled: countdownEnabled.value,
    targetMinutes: countdownEnabled.value ? targetMinutes.value : null,
  })
}

function applyGoalFields(row: {
  started_at: string
  goal_polarity?: GoalPolarity | null
  target_ended_at?: string | null
}): void {
  goalPolarity.value = row.goal_polarity ?? ''
  const target = row.target_ended_at
  if (target) {
    countdownEnabled.value = true
    const ms = Date.parse(target) - Date.parse(row.started_at)
    targetMinutes.value = Number.isFinite(ms) ? Math.max(1, Math.round(ms / 60_000)) : 25
  } else {
    countdownEnabled.value = false
    targetMinutes.value = 25
  }
}

function applyDraft(
  row: {
    started_at: string
    ended_at: string | null
    goal_polarity?: GoalPolarity | null
    target_ended_at?: string | null
  },
  desc: string,
): void {
  description.value = desc
  startLocal.value = isoToDateTimeLocal(row.started_at, timeZone.value)
  running.value = row.ended_at == null
  endLocal.value = row.ended_at ? isoToDateTimeLocal(row.ended_at, timeZone.value) : ''
  applyGoalFields(row)
  baseline.value = snapshot()
}

watch(
  () => [props.record, props.draft, props.editing] as const,
  ([row, createDraft, startEditing]) => {
    projectId.value = row?.project_id ?? null
    localEditing.value = startEditing === true
    if (row) {
      applyDraft(row, row.description)
      return
    }
    if (createDraft) applyDraft(createDraft, '')
  },
  { immediate: true },
)

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

function goalPayload(): {
  goal_polarity: GoalPolarity | null
  target_duration_ms?: number
  target_ended_at?: null
} {
  const polarity = goalPolarity.value || null
  if (countdownEnabled.value) {
    const minutes = Math.max(1, Math.round(Number(targetMinutes.value) || 1))
    return { goal_polarity: polarity, target_duration_ms: minutes * 60_000 }
  }
  return { goal_polarity: polarity, target_ended_at: null }
}

const save = useMutation({
  mutationFn: () => {
    const project =
      props.record && projectId.value !== (props.record.project_id ?? null)
        ? { project_id: projectId.value, project_version: props.record.project_version }
        : {}
    if (props.record && snapshot() === baseline.value && 'project_id' in project) {
      return patchTimeRecord(props.record.id, {
        ...project,
        timer_version: props.record.timer_version,
      })
    }
    const body = {
      description: description.value,
      started_at: dateTimeLocalToIso(startLocal.value, timeZone.value),
      ended_at: running.value ? null : dateTimeLocalToIso(endLocal.value, timeZone.value),
      ...goalPayload(),
    }
    // 拖选草稿在夏令时回拨时可能落在第二个同名时刻，未编辑的边界保留原始瞬间。
    const row = props.record ?? (props.draft?.ended_at ? props.draft : null)
    if (row) {
      if (startLocal.value === isoToDateTimeLocal(row.started_at, timeZone.value))
        body.started_at = row.started_at
      if (
        row.ended_at &&
        !running.value &&
        endLocal.value === isoToDateTimeLocal(row.ended_at, timeZone.value)
      )
        body.ended_at = row.ended_at
    }
    if (props.record) {
      const row = props.record
      if (
        Date.parse(body.started_at) > Date.now() ||
        (body.ended_at &&
          (Date.parse(body.ended_at) < Date.parse(body.started_at) ||
            Date.parse(body.ended_at) > Date.now()))
      )
        throw new RangeError(t('app.time.segment.invalid'))
      const patch = { ...body, ...project, timer_version: row.timer_version }
      // 仅改描述时保留原始秒、倒计时终点和提醒状态。
      if (
        body.started_at === row.started_at &&
        countdownEnabled.value === Boolean(row.target_ended_at) &&
        (!row.target_ended_at ||
          targetMinutes.value ===
            Math.max(
              1,
              Math.round((Date.parse(row.target_ended_at) - Date.parse(row.started_at)) / 60000),
            ))
      ) {
        delete patch.target_duration_ms
        delete patch.target_ended_at
      }
      return patchTimeRecord(row.id, patch)
    }
    return createTimeRecord(projectId.value ? { ...body, project_id: projectId.value } : body)
  },
  onSuccess: () => {
    invalidate()
    baseline.value = snapshot()
  },
  onError: (error) => {
    toasts.error(
      isApiError(error) || error instanceof RangeError ? error.message : t('common.error.generic'),
    )
  },
})

const remove = useMutation({
  mutationFn: (row: TimeRecordOut) => deleteTimeRecord(row.id, row.timer_version),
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

const detailPolarity = computed(() => {
  const value = props.record?.goal_polarity
  if (value === 'longer') return t('app.time.editor.polarityLonger')
  if (value === 'shorter') return t('app.time.editor.polarityShorter')
  return null
})

const detailTargetMs = computed(() => {
  const row = props.record
  const target = row?.target_ended_at
  if (!row || !target) return null
  const ms = Date.parse(target) - Date.parse(row.started_at)
  return Number.isFinite(ms) && ms > 0 ? ms : null
})

async function onDelete(): Promise<void> {
  const row = props.record
  if (!row || removing.value) return
  const ok = await confirm({
    title: t('app.time.editor.deleteTitle'),
    description: t('app.time.editor.deleteBody'),
    confirmLabel: t('app.time.editor.delete'),
    destructive: true,
  })
  if (ok && props.record === row) remove.mutate(row)
}

function isDirty(): boolean {
  if (props.record == null && props.draft == null) return false
  return projectId.value !== (props.record?.project_id ?? null) || snapshot() !== baseline.value
}

async function persist(): Promise<boolean> {
  if (save.isPending.value || (props.record == null && props.draft == null)) return false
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

function onOpenChange(next: boolean): void {
  if (!next) void maybeClose()
}

defineExpose({ maybeClose, isDirty, save: persist })
</script>

<template>
  <ResponsiveDetailPanel
    :open="open"
    :split="split"
    :aria-label="title"
    @update:open="onOpenChange"
  >
    <div class="flex h-full min-h-0 flex-col">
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
        <div v-if="!showingForm" class="flex flex-col gap-3 text-sm">
          <slot name="linked" />
          <TimerActions v-if="record" :record="record" @done="emit('close')" />
          <p class="text-content">{{ description || t('app.time.untitled') }}</p>
          <p v-if="record" class="text-content-muted tabular-nums">
            {{ t('app.time.editor.start') }} ·
            {{ formatDateTimeLabel(record.started_at, locale, timeZone) }}
          </p>
          <p v-if="record?.ended_at" class="text-content-muted tabular-nums">
            {{ t('app.time.editor.end') }} ·
            {{ formatDateTimeLabel(record.ended_at, locale, timeZone) }}
          </p>
          <p v-else class="text-content-muted">{{ t('app.time.editor.running') }}</p>
          <p v-if="detailPolarity" class="text-content-muted">
            {{ t('app.time.editor.polarity') }}: {{ detailPolarity }}
          </p>
          <p v-if="detailTargetMs != null" class="text-content-muted tabular-nums">
            {{ t('app.time.editor.target') }}: {{ format(detailTargetMs) }}
          </p>
          <div class="mt-4 flex flex-wrap gap-2">
            <Button type="button" @click="localEditing = true">{{
              t('common.action.edit')
            }}</Button>
            <Button type="button" variant="destructive" :disabled="removing" @click="onDelete">
              {{ t('app.time.editor.delete') }}
            </Button>
          </div>
        </div>
        <form v-else class="flex flex-col gap-3" @submit.prevent="onSubmit">
          <label class="grid min-w-0 gap-1 text-sm"
            >{{ t('app.tasks.org.project') }}<ProjectPicker v-model="projectId" :disabled="saving"
          /></label>
          <div class="flex flex-col gap-1">
            <Label for="time-desc">{{ t('app.time.editor.description') }}</Label>
            <Input id="time-desc" v-model="description" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="time-start">{{ t('app.time.editor.start') }}</Label>
            <Input id="time-start" v-model="startLocal" type="datetime-local" />
          </div>
          <label v-if="!record?.ended_at" class="text-content flex items-center gap-2 text-sm">
            <input v-model="running" :disabled="!!record?.paused" type="checkbox" />
            {{ t('app.time.editor.running') }}
          </label>
          <div v-if="!running" class="flex flex-col gap-1">
            <Label for="time-end">{{ t('app.time.editor.end') }}</Label>
            <Input id="time-end" v-model="endLocal" type="datetime-local" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="time-polarity">{{ t('app.time.editor.polarity') }}</Label>
            <select
              id="time-polarity"
              v-model="goalPolarity"
              class="border-input bg-background text-content h-9 rounded-md border px-3 text-sm"
            >
              <option value="">{{ t('app.time.editor.polarityUnset') }}</option>
              <option value="longer">{{ t('app.time.editor.polarityLonger') }}</option>
              <option value="shorter">{{ t('app.time.editor.polarityShorter') }}</option>
            </select>
          </div>
          <label class="text-content flex items-center gap-2 text-sm">
            <input v-model="countdownEnabled" type="checkbox" />
            {{ t('app.time.editor.countdown') }}
          </label>
          <div v-if="countdownEnabled" class="flex flex-col gap-1">
            <Label for="time-target-minutes">{{ t('app.time.editor.targetMinutes') }}</Label>
            <Input
              id="time-target-minutes"
              v-model.number="targetMinutes"
              type="number"
              min="1"
              step="1"
            />
          </div>
          <div class="mt-4 flex flex-wrap gap-2">
            <Button
              v-if="!isCreate"
              type="button"
              variant="destructive"
              :disabled="removing"
              @click="onDelete"
            >
              {{ t('app.time.editor.delete') }}
            </Button>
            <Button type="submit" :disabled="saving || readOnly">
              {{ t('app.time.editor.save') }}
            </Button>
          </div>
        </form>
      </div>
    </div>
  </ResponsiveDetailPanel>
</template>
