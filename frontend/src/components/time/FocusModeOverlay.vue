<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useNow } from '@vueuse/core'
import { useQuery } from '@tanstack/vue-query'
import { Settings2, X } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { fetchEventOccurrences, type EventOccurrenceOut } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchRunningTimeRecords, type TimeRecordOut } from '@/api/time'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useFocusMode } from '@/composables/useFocusMode'
import {
  focusCountdownMs,
  formatFocusClock,
  formatFocusTimer,
  type FocusDisplayMode,
} from '@/lib/focusTimerDisplay'

/** Fields not yet in regenerated schema.d.ts. */
type FocusTimeRecord = TimeRecordOut & {
  goal_polarity?: 'longer' | 'shorter' | null
  target_ended_at?: string | null
}

const { t, locale } = useI18n()
const now = useNow({ interval: 1000 })
const { open, selectedRecordId, prefs, closeFocus, setSelectedRecordId, patchPrefs } =
  useFocusMode()

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
  enabled: open,
  refetchInterval: computed(() => (open.value ? 3000 : false)),
  refetchIntervalInBackground: false,
})

const running = computed(() => (runningQuery.data.value ?? []) as FocusTimeRecord[])

watch(
  running,
  (rows) => {
    if (!open.value) return
    if (rows.length === 0) {
      setSelectedRecordId(null)
      return
    }
    const stillThere = rows.some((row) => row.id === selectedRecordId.value)
    if (!stillThere) setSelectedRecordId(rows[0]!.id)
  },
  { immediate: true },
)

const selected = computed(() => {
  const id = selectedRecordId.value
  if (id == null) return running.value[0] ?? null
  return running.value.find((row) => row.id === id) ?? running.value[0] ?? null
})

const calendarWindow = ref<{ start: string; end: string } | null>(null)

function refreshCalendarWindow(): void {
  const t0 = Date.now()
  calendarWindow.value = {
    start: new Date(t0 - 2 * 60 * 60_000).toISOString(),
    end: new Date(t0 + 2 * 60 * 60_000).toISOString(),
  }
}

watch(
  open,
  (isOpen) => {
    if (isOpen) refreshCalendarWindow()
  },
  { immediate: true },
)

const calendarQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.events.list({
      start: calendarWindow.value?.start,
      end: calendarWindow.value?.end,
    }),
  ),
  queryFn: ({ queryKey, signal }) => {
    const win = queryKey[1]
    if (!win.start || !win.end) return Promise.resolve([] as EventOccurrenceOut[])
    return fetchEventOccurrences({ start: win.start, end: win.end, limit: 50 }, signal)
  },
  enabled: computed(() => open.value && prefs.value.showCalendar && calendarWindow.value != null),
  refetchInterval: computed(() => (open.value && prefs.value.showCalendar ? 60_000 : false)),
})

function isOverlapping(occ: EventOccurrenceOut, at: Date): boolean {
  const start = Date.parse(occ.instance_start)
  const end = Date.parse(occ.instance_end)
  if (!Number.isFinite(start) || !Number.isFinite(end)) return false
  const t0 = at.getTime()
  return start <= t0 && t0 < end
}

const currentEventSummary = computed(() => {
  if (!prefs.value.showCalendar) return null
  const hit = (calendarQuery.data.value ?? []).find((occ) => isOverlapping(occ, now.value))
  return hit?.summary?.trim() || null
})

const titleText = computed(() => {
  const row = selected.value
  if (!row || !prefs.value.showName) return null
  return row.description || row.linked_summary || t('app.time.untitled')
})

const timerText = computed(() => {
  if (prefs.value.displayMode === 'clock') {
    return formatFocusClock(now.value, locale.value)
  }
  const row = selected.value
  if (!row) return formatFocusTimer(0)
  return formatFocusTimer(focusCountdownMs(row, now.value))
})

function listLabel(row: FocusTimeRecord): string {
  return row.description || row.linked_summary || t('app.time.untitled')
}

function onDisplayMode(value: unknown): void {
  const mode: FocusDisplayMode = value === 'clock' ? 'clock' : 'countdown'
  patchPrefs({ displayMode: mode })
}
</script>

<template>
  <Transition name="focus-mode">
    <div
      v-if="open"
      class="fixed inset-0 z-overlay flex flex-col bg-black text-white duration-slow"
      role="dialog"
      :aria-modal="open ? 'true' : undefined"
      :aria-hidden="!open"
      :aria-label="t('app.time.focus.title')"
      :style="{ pointerEvents: open ? 'auto' : 'none' }"
      data-testid="focus-mode-overlay"
    >
      <div class="flex items-center justify-between gap-2 p-4">
        <DropdownMenu>
          <DropdownMenuTrigger as-child>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              class="size-9 text-white/70 hover:bg-white/10 hover:text-white"
              :aria-label="t('app.time.focus.settings')"
            >
              <Settings2 class="size-5" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" class="z-overlay min-w-48">
            <DropdownMenuLabel>{{ t('app.time.focus.settings') }}</DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuCheckboxItem
              :model-value="prefs.showName"
              @update:model-value="patchPrefs({ showName: $event === true })"
            >
              {{ t('app.time.focus.showName') }}
            </DropdownMenuCheckboxItem>
            <DropdownMenuCheckboxItem
              :model-value="prefs.showCalendar"
              @update:model-value="patchPrefs({ showCalendar: $event === true })"
            >
              {{ t('app.time.focus.showCalendar') }}
            </DropdownMenuCheckboxItem>
            <DropdownMenuSeparator />
            <DropdownMenuRadioGroup
              :model-value="prefs.displayMode"
              @update:model-value="onDisplayMode"
            >
              <DropdownMenuRadioItem value="countdown">
                {{ t('app.time.focus.showCountdown') }}
              </DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="clock">
                {{ t('app.time.focus.showClock') }}
              </DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>

        <Button
          type="button"
          variant="ghost"
          size="icon"
          class="size-9 text-white/70 hover:bg-white/10 hover:text-white"
          :aria-label="t('app.time.focus.exit')"
          @click="closeFocus"
        >
          <X class="size-5" />
        </Button>
      </div>

      <div class="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 px-6 pb-16">
        <p
          v-if="titleText"
          class="max-w-3xl truncate text-center text-lg font-medium text-white/80 sm:text-xl"
        >
          {{ titleText }}
        </p>

        <p
          class="text-center font-light tabular-nums tracking-tight text-white"
          style="font-size: clamp(3.5rem, 14vw, 9rem); line-height: 1"
          data-testid="focus-mode-timer"
        >
          {{ timerText }}
        </p>

        <p
          v-if="prefs.showCalendar && currentEventSummary"
          class="max-w-2xl truncate text-center text-sm text-white/45 sm:text-base"
          data-testid="focus-mode-calendar"
        >
          {{ currentEventSummary }}
        </p>

        <p v-else-if="running.length === 0" class="text-sm text-white/40">
          {{ t('app.time.focus.empty') }}
        </p>
      </div>

      <ul
        v-if="running.length > 1"
        class="absolute bottom-6 left-1/2 flex max-w-[min(100%-2rem,36rem)] -translate-x-1/2 flex-wrap justify-center gap-2"
        :aria-label="t('app.time.focus.runningList')"
      >
        <li v-for="row in running" :key="row.id">
          <button
            type="button"
            class="max-w-48 truncate rounded-md px-3 py-1.5 text-sm transition-colors"
            :class="
              row.id === selected?.id
                ? 'bg-white/20 text-white'
                : 'bg-white/5 text-white/55 hover:bg-white/10 hover:text-white/80'
            "
            @click="setSelectedRecordId(row.id)"
          >
            {{ listLabel(row) }}
          </button>
        </li>
      </ul>
    </div>
  </Transition>
</template>

<style scoped>
.focus-mode-enter-active {
  transition:
    opacity var(--duration-slow) var(--ease-enter),
    transform var(--duration-slow) var(--ease-enter);
}

.focus-mode-leave-active {
  transition: opacity var(--duration-slow) var(--ease-exit);
}

.focus-mode-enter-from,
.focus-mode-leave-to {
  opacity: 0;
}
</style>
