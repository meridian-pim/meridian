<script setup lang="ts">
import TimerActions from './TimerActions.vue'
import { computed } from 'vue'
import { useNow } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { useFocusMode } from '@/composables/useFocusMode'
import { useAuthStore } from '@/stores/auth'
import { formatDateTimeLabel } from '@/lib/datetime'
import { formatFocusTimer } from '@/lib/focusTimerDisplay'
import { Button } from '@/components/ui/button'
import { useI18n } from 'vue-i18n'

import { fetchPausedTimeRecords, fetchRunningTimeRecords } from '@/api/time'
import { queryKeys } from '@/api/queryKeys'
import { useTimeDuration } from '@/composables/useTimeDuration'
import { recordDurationMs } from '@/lib/timeDuration'

const props = defineProps<{ menuNow?: Date; primaryId?: number }>()
const emit = defineEmits<{ open: [id: number]; primary: [id: number] }>()
const { setSelectedRecordId } = useFocusMode()
const auth = useAuthStore()
const zone = computed(() => auth.user?.default_tzid ?? 'UTC')
const { t, locale } = useI18n()

const { format } = useTimeDuration()
// 菜单和普通工时页是两个固定挂载点。菜单直接消费顶栏的同一秒快照。
const menu = computed(() => props.menuNow != null)
const pageNow = useNow({ interval: 1000, immediate: !menu.value })
const now = computed(() => props.menuNow ?? pageNow.value)

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
})

const pausedQuery = useQuery({
  queryKey: queryKeys.time.paused,
  queryFn: ({ signal }) => fetchPausedTimeRecords(signal),
  retry: false,
})
const running = computed(() => {
  const live = runningQuery.data.value ?? []
  const ids = new Set(live.map((row) => row.id))
  return [...live, ...(pausedQuery.data.value ?? []).filter((row) => !ids.has(row.id))]
})
function updated(row: { id: number; ended_at: string | null }) {
  if (!row.ended_at && menu.value) setSelectedRecordId(row.id)
}
</script>

<template>
  <ul v-if="running.length" class="flex flex-col gap-1" data-testid="timer-list">
    <li
      v-for="row in running"
      :key="row.id"
      :data-timer-id="row.id"
      class="bg-surface-sunken flex flex-wrap items-center justify-between gap-2 rounded-md px-3 py-2"
    >
      <div class="flex w-full min-w-0 items-center gap-2">
        <button
          type="button"
          v-if="menu"
          class="flex min-w-0 flex-1 flex-col text-left hover:underline"
          @click="emit('open', row.id)"
        >
          <span class="w-full break-words text-sm font-medium">{{
            row.description || row.linked_summary || t('app.time.untitled')
          }}</span>
          <span class="text-content-muted w-full truncate text-xs"
            >{{ row.linked_summary && row.description ? row.linked_summary + ' · ' : ''
            }}{{ formatDateTimeLabel(row.started_at, locale, zone) }} · #{{ row.id }}</span
          >
        </button>
        <span v-else class="text-content min-w-0 flex-1 truncate text-sm"
          ><strong v-if="row.paused">{{ t('app.time.segment.paused') }} · </strong>
          {{ row.description || row.linked_summary || t('app.time.untitled') }}
        </span>
        <span data-testid="record-elapsed" class="text-brand tabular-nums text-sm">
          <strong v-if="menu && row.paused" class="text-content-muted text-xs"
            >{{ t('app.time.segment.paused') }} · </strong
          >{{
            menu
              ? formatFocusTimer(recordDurationMs(row.started_at, row.ended_at, now))
              : format(recordDurationMs(row.started_at, row.ended_at, now))
          }}
        </span>
      </div>
      <Button
        v-if="menu && !row.ended_at && (runningQuery.data.value?.length ?? 0) > 1"
        variant="ghost"
        size="sm"
        class="h-7 px-2 text-xs"
        :aria-pressed="primaryId === row.id"
        @click="emit('primary', row.id)"
        >{{ t(primaryId === row.id ? 'app.time.menu.primary' : 'app.time.menu.choose') }}</Button
      >
      <TimerActions v-if="row.timer_version" :record="row" compact @done="updated" />
      <span v-else class="text-content-muted text-xs">{{ t('app.time.segment.stale') }}</span>
    </li>
  </ul>
</template>
