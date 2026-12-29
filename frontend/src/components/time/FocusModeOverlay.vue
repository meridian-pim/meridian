<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { DialogContent, DialogPortal, DialogRoot, DialogTitle } from 'reka-ui'
import { useRoute, useRouter } from 'vue-router'
import { expectedSessionUser } from '@/lib/sessionGuard'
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
const { open, selectedRecordId, prefs, openFocus, closeFocus, setSelectedRecordId, patchPrefs } =
  useFocusMode()

const router = useRouter()
const route = useRoute()

function isFocusEntry(): boolean {
  const state = router.options.history.state
  return (
    state.focusOwner != null &&
    state.focusOwner === expectedSessionUser() &&
    state.focusPath === route.fullPath
  )
}

let exiting = false
function syncFocusEntry(): void {
  if (isFocusEntry()) {
    const id = router.options.history.state.focusRecord
    openFocus(typeof id === 'number' ? id : null)
  } else {
    closeFocus()
  }
}

onMounted(syncFocusEntry)
const removeHook = router.afterEach((_to, _from, failure) => {
  exiting = false
  if (!failure) syncFocusEntry()
})
onUnmounted(removeHook)

function exitFocus(): void {
  if (exiting) return
  if (!isFocusEntry()) return closeFocus()
  exiting = true
  router.back()
}

function selectRecord(id: number): void {
  setSelectedRecordId(id)
  if (isFocusEntry() && router.options.history.state.focusRecord !== id) {
    router.options.history.replace(route.fullPath, { focusRecord: id })
  }
}

function restoreFocus(event: Event): void {
  event.preventDefault()
  const trigger = document.querySelector<HTMLElement>('[data-testid="focus-mode-button"]')
  const target = trigger?.getClientRects().length
    ? trigger
    : document.getElementById('main-content')
  target?.focus({ preventScroll: true })
}

const runningQuery = useQuery({
  queryKey: queryKeys.time.running,
  queryFn: ({ signal }) => fetchRunningTimeRecords(signal),
  enabled: open,
  refetchInterval: computed(() => (open.value ? 3000 : false)),
  refetchIntervalInBackground: false,
})

const running = computed(() => (runningQuery.data.value ?? []) as FocusTimeRecord[])

watch(
  [running, open, runningQuery.isPending, runningQuery.isError],
  ([rows]) => {
    if (!open.value || runningQuery.isPending.value || runningQuery.isError.value) return
    if (rows.length === 0) {
      setSelectedRecordId(null)
      return
    }
    const stillThere = rows.some((row) => row.id === selectedRecordId.value)
    if (!stillThere) selectRecord(rows[0]!.id)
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
  <DialogRoot :open="open" @update:open="!$event && exitFocus()">
    <DialogPortal>
      <DialogContent
        data-slot="dialog-content"
        class="fixed inset-0 z-overlay flex flex-col overflow-y-auto bg-black text-white outline-none"
        :aria-describedby="undefined"
        data-testid="focus-mode-overlay"
        @close-auto-focus="restoreFocus"
      >
        <DialogTitle class="sr-only">{{ t('app.time.focus.title') }}</DialogTitle>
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
            @click="exitFocus"
          >
            <X class="size-5" />
          </Button>
        </div>

        <div class="flex flex-1 flex-col items-center justify-center gap-4 px-6 pb-6">
          <p
            v-if="titleText"
            tabindex="0"
            class="max-h-[35dvh] w-full max-w-3xl overflow-y-auto whitespace-pre-wrap [overflow-wrap:anywhere] text-center text-lg font-medium text-white/80 sm:text-xl"
          >
            {{ titleText }}
          </p>

          <p
            class="text-center font-light tabular-nums tracking-tight text-white"
            style="font-size: clamp(2.25rem, 14vw, 9rem); line-height: 1"
            data-testid="focus-mode-timer"
          >
            {{ timerText }}
          </p>

          <p
            v-if="prefs.showCalendar && currentEventSummary"
            tabindex="0"
            class="max-h-[18dvh] w-full max-w-2xl overflow-y-auto [overflow-wrap:anywhere] text-center text-sm text-white/45 sm:text-base"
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
          class="mx-auto flex w-full max-w-xl shrink-0 flex-wrap justify-center gap-2 px-4 pb-6"
          :aria-label="t('app.time.focus.runningList')"
        >
          <li v-for="row in running" :key="row.id" class="min-w-0 max-w-48">
            <button
              type="button"
              class="max-w-full truncate sm:max-w-48 rounded-md px-3 py-1.5 text-sm transition-colors"
              :class="
                row.id === selected?.id
                  ? 'bg-white/20 text-white'
                  : 'bg-white/5 text-white/55 hover:bg-white/10 hover:text-white/80'
              "
              :aria-pressed="row.id === selected?.id"
              @click="selectRecord(row.id)"
            >
              {{ listLabel(row) }}
            </button>
          </li>
        </ul>
      </DialogContent>
    </DialogPortal>
  </DialogRoot>
</template>

<style scoped>
[data-slot='dialog-content'] {
  transition: opacity var(--duration-slow) var(--ease-enter);
}

[data-slot='dialog-content'][data-state='closed'] {
  opacity: 0;
}

@starting-style {
  [data-slot='dialog-content'] {
    opacity: 0;
  }
}
</style>
