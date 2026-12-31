<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useNow } from '@vueuse/core'
import { parseDateTime, toZoned } from '@internationalized/date'
import { isApiError } from '@/api/client'
import {
  applyTimerAction,
  fetchRunningTimeRecords,
  type TimeRecordOut,
  type TimerAction,
} from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { isoToDateTimeLocal } from '@/components/calendar/eventTime'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
const props = defineProps<{ record: TimeRecordOut; compact?: boolean }>()
const emit = defineEmits<{ done: [next: TimeRecordOut] }>()
const { t, locale } = useI18n()
const toast = useToast()
const client = useQueryClient()
const auth = useAuthStore()
const zone = computed(() => auth.user?.default_tzid ?? 'UTC')
const running = useQuery({
  enabled: computed(() => Boolean(props.record.timer_version) && !!props.record.ended_at),
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})
const mode = ref<'split' | 'switch' | 'finish' | 'correct' | null>(null)
const wall = ref('')
const point = ref<number>()
const source = ref<TimeRecordOut>()
const nextTitle = ref('')
const { now, pause, resume } = useNow({ interval: 1000, controls: true })
watch(
  mode,
  (value) => {
    if (value && value !== 'switch') resume()
    else pause()
  },
  { immediate: true },
)
const stamp = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      timeZone: zone.value,
      dateStyle: 'medium',
      timeStyle: 'medium',
    }),
)
const live = computed(() => !props.record.ended_at)
const choices = computed(() => running.data.value ?? [])
const title = (row: TimeRecordOut) =>
  row.description || row.linked_summary || t('app.time.untitled')
function choose(ms: number) {
  ms = Math.floor(ms / 1000) * 1000
  point.value = ms
  wall.value =
    isoToDateTimeLocal(new Date(ms).toISOString(), zone.value) +
    ':' +
    String(new Date(ms).getUTCSeconds()).padStart(2, '0')
}
function change(value: string) {
  wall.value = value
  try {
    point.value = toZoned(parseDateTime(value), zone.value, 'reject').toDate().getTime()
  } catch {
    point.value = undefined
  }
}
function show(op: NonNullable<typeof mode.value>) {
  mode.value = mode.value === op ? null : op
  const start = Date.parse(props.record.started_at)
  source.value = choices.value[0]
  nextTitle.value = ''
  if (op === 'switch') return
  choose(
    op === 'split'
      ? Math.floor((start + Date.parse(props.record.ended_at!)) / 2)
      : op === 'correct'
        ? start
        : Date.now() - 600000,
  )
}
watch([() => props.record.id, () => props.record.timer_version], () => {
  mode.value = null
})
const valid = computed(() => {
  if (mode.value === 'switch')
    return live.value
      ? !!nextTitle.value.trim()
      : choices.value.some(
          (r) => r.id === source.value?.id && r.timer_version === source.value.timer_version,
        )
  const at = point.value
  if (at == null || at > now.value.getTime()) return false
  if (mode.value === 'correct') return at !== Date.parse(props.record.started_at)
  const r = props.record
  return at > Date.parse(r.started_at) && (!r.ended_at || at < Date.parse(r.ended_at))
})
const mutation = useMutation({
  retry: false,
  mutationFn: ({ row, body }: { row: TimeRecordOut; body: Omit<TimerAction, 'version'> }) =>
    applyTimerAction(row, body),
  onSuccess: (row) => {
    mode.value = null
    toast.success(t('app.time.segment.saved'))
    emit('done', row)
  },
  onError: (e) =>
    toast.error(isApiError(e) && e.status !== 409 ? e.message : t('app.time.segment.stale')),
  onSettled: () => client.invalidateQueries({ queryKey: queryKeys.time.all }),
})
function act(action: TimerAction['action']) {
  if (mutation.isPending.value) return
  let row = props.record
  const body: Omit<TimerAction, 'version'> = { action }
  if (action === 'switch') {
    if (live.value) body.description = nextTitle.value.trim()
    else {
      body.target_id = row.id
      body.target_version = row.timer_version
      row = source.value!
    }
  }
  if (mode.value === action && point.value != null && action !== 'switch')
    body.at = new Date(point.value).toISOString()
  mutation.mutate({ row, body })
}
function finishNow() {
  mode.value = null
  act('finish')
}
const busy = computed(() => readOnly.value || mutation.isPending.value)
</script>
<template>
  <div v-if="record.timer_version" class="min-w-0 space-y-2 text-sm">
    <div
      class="gap-1"
      :class="
        compact && live
          ? 'grid grid-cols-6 [&>button]:col-span-2 [&>button:nth-child(n+4)]:col-span-3'
          : 'flex flex-wrap'
      "
    >
      <Button v-if="live" size="sm" variant="outline" :disabled="busy" @click="act('pause')">{{
        t('app.time.segment.pause')
      }}</Button>
      <Button
        v-if="record.paused"
        size="sm"
        variant="outline"
        :disabled="busy"
        @click="act('resume')"
        >{{ t('app.time.segment.resume') }}</Button
      >
      <Button v-if="live || record.paused" size="sm" :disabled="busy" @click="finishNow">{{
        t('app.time.segment.finish')
      }}</Button>
      <Button v-else size="sm" :disabled="busy" @click="act('restart')">{{
        t('app.time.segment.restart')
      }}</Button>
      <Button
        v-if="live || choices.length"
        size="sm"
        variant="ghost"
        :disabled="busy"
        @click="show('switch')"
        >{{ t(live ? 'app.time.segment.switch' : 'app.time.segment.switchHere') }}</Button
      >
      <Button v-if="live" size="sm" variant="ghost" :disabled="busy" @click="show('finish')">{{
        t('app.time.segment.earlier')
      }}</Button>
      <Button v-if="live" size="sm" variant="ghost" :disabled="busy" @click="show('correct')">{{
        t('app.time.segment.correct')
      }}</Button>
      <Button
        v-if="!live && !record.paused && !compact"
        size="sm"
        variant="outline"
        :disabled="busy"
        @click="show('split')"
        >{{ t('app.time.segment.split') }}</Button
      >
    </div>
    <form
      v-if="mode"
      class="bg-surface flex flex-col gap-2 rounded-md p-2"
      @submit.prevent="valid && mode && act(mode)"
      @keydown.esc.stop.prevent="mode = null"
    >
      <template v-if="mode === 'switch'">
        <label v-if="live"
          >{{ title(record) }} → {{ t('app.time.segment.next')
          }}<Input v-model="nextTitle" required maxlength="4096"
        /></label>
        <label v-else
          >{{ t('app.time.segment.source')
          }}<select
            v-model="source"
            class="border-border-subtle bg-surface block w-full rounded-md border p-2"
          >
            <option v-for="r in choices" :key="r.id" :value="r">
              {{ title(r) }} · {{ stamp.format(Date.parse(r.started_at)) }}
            </option></select
          >→ {{ title(record) }}</label
        >
      </template>
      <template v-else>
        <div v-if="mode !== 'split'" class="flex flex-wrap gap-1">
          <Button
            v-for="n in [1, 5, 10, 15, 30]"
            :key="n"
            type="button"
            variant="outline"
            size="sm"
            :disabled="
              mode === 'finish' && now.getTime() - n * 60000 <= Date.parse(record.started_at)
            "
            @click="choose(Date.now() - n * 60000)"
            >{{ t('app.time.segment.ago', { n }) }}</Button
          >
        </div>
        <label
          >{{
            t(
              mode === 'split'
                ? 'app.time.segment.splitAt'
                : mode === 'correct'
                  ? 'app.time.editor.start'
                  : 'app.time.editor.end',
            )
          }}
          ({{ zone }})
          <input
            class="border-border-subtle block w-full min-w-0 rounded border py-1"
            data-testid="timer-at"
            type="datetime-local"
            step="any"
            :value="wall"
            @input="change(($event.target as HTMLInputElement).value)"
        /></label>
        <p class="text-content-muted text-xs">
          {{ stamp.format(Date.parse(record.started_at)) }} →
          {{ record.ended_at ? stamp.format(Date.parse(record.ended_at)) : t('app.time.running') }}
        </p>
      </template>
      <p v-if="!valid" class="text-danger text-xs" role="alert">
        {{ t('app.time.segment.invalid') }}
      </p>
      <div class="flex justify-end gap-2">
        <Button type="button" variant="ghost" :disabled="busy" @click="mode = null">{{
          t('common.action.cancel')
        }}</Button>
        <Button type="submit" :disabled="busy || !valid">{{ t('app.time.apply') }}</Button>
      </div>
    </form>
  </div>
</template>
