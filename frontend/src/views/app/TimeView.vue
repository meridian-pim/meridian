<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize } from '@vueuse/core'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isApiError } from '@/api/client'
import { fetchEventOccurrences } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks } from '@/api/tasks'
import {
  deleteTimeRecord,
  fetchTimeRecord,
  fetchTimeRecords,
  patchTimeRecord,
  type TimeRecordOut,
} from '@/api/time'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import { omitNewQuery } from '@/components/shell/createNav'
import TimeRecordEditor from '@/components/time/TimeRecordEditor.vue'
import TimeReport from '@/components/time/TimeReport.vue'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import TimerBar from '@/components/time/TimerBar.vue'
import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { parseDate } from '@internationalized/date'
import { addDaysYmd, dayBoundsIso, formatCivilDateLabel, todayInZone } from '@/lib/datetime'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useAuthStore } from '@/stores/auth'
import { confirm } from '@/composables/useConfirm'
import { useHotkeys } from '@/composables/useHotkeys'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'

const { t, locale } = useI18n()
const auth = useAuthStore()
const filters = useCalendarFilterStore()
const toasts = useToast()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const layoutRef = ref<HTMLElement | null>(null)
const { width: layoutWidth } = useElementSize(layoutRef)
const useSplitDetail = computed(() => layoutWidth.value >= 1200)

const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const weekStart = computed(() => auth.user?.week_start ?? 1)
const today = computed(() => todayInZone(timeZone.value))
const date = computed(() => {
  const raw = typeof route.query.date === 'string' ? route.query.date : ''
  return /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : today.value
})
const rangeMode = computed((): 'day' | 'week' => (route.query.range === 'week' ? 'week' : 'day'))
const tab = computed(() => (route.query.tab === 'report' ? 'report' : 'timeline'))

function isoDayOfWeek(ymd: string): number {
  const [year, month, day] = ymd.split('-').map(Number) as [number, number, number]
  const jsDow = new Date(Date.UTC(year, month - 1, day)).getUTCDay()
  return jsDow === 0 ? 7 : jsDow
}

function startOfWeekYmd(ymd: string): string {
  const offset = (isoDayOfWeek(ymd) - weekStart.value + 7) % 7
  return parseDate(ymd).subtract({ days: offset }).toString()
}

const weekStartYmd = computed(() => startOfWeekYmd(date.value))
const bounds = computed(() =>
  rangeMode.value === 'week'
    ? dayBoundsIso(weekStartYmd.value, timeZone.value, 7)
    : dayBoundsIso(date.value, timeZone.value),
)
const isToday = computed(() => date.value === today.value)
const includesToday = computed(() => {
  if (rangeMode.value === 'day') return isToday.value
  const weekEnd = addDaysYmd(weekStartYmd.value, 6)
  return today.value >= weekStartYmd.value && today.value <= weekEnd
})
const headerTitle = computed(() => {
  if (rangeMode.value === 'day') return date.value
  const start = formatCivilDateLabel(weekStartYmd.value, locale.value, timeZone.value)
  const end = formatCivilDateLabel(addDaysYmd(weekStartYmd.value, 6), locale.value, timeZone.value)
  return t('app.time.weekRange', { start, end })
})

function setDate(ymd: string): void {
  void router.replace({
    query: { ...route.query, id: undefined, date: ymd === today.value ? undefined : ymd },
  })
}

function setRangeMode(mode: 'day' | 'week'): void {
  void router.replace({ query: { ...route.query, range: mode === 'week' ? mode : undefined } })
}

function stepDate(delta: number): void {
  if (rangeMode.value === 'week') {
    setDate(addDaysYmd(weekStartYmd.value, delta * 7))
    return
  }
  setDate(addDaysYmd(date.value, delta))
}

function setTab(next: 'timeline' | 'report'): void {
  void router.replace({
    query: { ...route.query, tab: next === 'timeline' ? undefined : next },
  })
}

const eventsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.events.list({ start: bounds.value.start, end: bounds.value.end }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchEventOccurrences({ start: queryKey[1].start!, end: queryKey[1].end! }, signal),
  placeholderData: keepPreviousData,
})

const tasksQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: bounds.value.start,
      end: bounds.value.end,
      filters: {},
    }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchTasks({ view: 'all', start: queryKey[1].start, end: queryKey[1].end, limit: 200 }, signal),
  placeholderData: keepPreviousData,
})

const recordsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.time.list({ start: bounds.value.start, end: bounds.value.end }),
  ),
  queryFn: ({ queryKey, signal }) => fetchTimeRecords(queryKey[1], signal),
  placeholderData: keepPreviousData,
})

const visibleEvents = computed(() =>
  (eventsQuery.data.value ?? []).filter((item) => filters.isVisible(item.collection_id)),
)
const visibleTasks = computed(() =>
  (tasksQuery.data.value?.items ?? []).filter((item) => filters.isVisible(item.collection_id)),
)

const selected = ref<TimeRecordOut | null>(null)
const draft = ref<{ started_at: string; ended_at: string | null } | null>(null)
const editorEditing = ref(false)
const editorRef = ref<{
  maybeClose: () => Promise<boolean>
  isDirty: () => boolean
  save: () => Promise<boolean>
} | null>(null)
const { confirmLeave } = useUnsavedGuard({
  isDirty: () => editorRef.value?.isDirty() ?? false,
  save: async () => editorRef.value?.save() ?? false,
})
const contextOpen = ref(false)
const contextPos = ref({ x: 0, y: 0 })
const contextRecord = ref<TimeRecordOut | null>(null)
const pickerOpen = ref(false)
const pickerDate = ref<string | null>(null)

watch(pickerOpen, (open) => {
  if (open) pickerDate.value = date.value
})

function onPickerDate(value: string | null): void {
  if (!value) return
  setDate(value)
  pickerOpen.value = false
}

function closeEditor(): void {
  selected.value = null
  draft.value = null
}

async function openCreateDraft(startedAt: string, endedAt: string | null): Promise<void> {
  if (!(await confirmLeave())) return
  selected.value = null
  draft.value = { started_at: startedAt, ended_at: endedAt }
  editorEditing.value = true
}

async function openCreateRunning(): Promise<void> {
  await openCreateDraft(new Date().toISOString(), null)
}

async function openRecord(record: TimeRecordOut, editing = false): Promise<void> {
  const switching =
    draft.value != null || (selected.value != null && selected.value.id !== record.id)
  if (switching && !(await confirmLeave())) return
  draft.value = null
  selected.value = record
  editorEditing.value = editing
}

function onContext(record: TimeRecordOut, event: MouseEvent): void {
  contextRecord.value = record
  contextPos.value = { x: event.clientX, y: event.clientY }
  contextOpen.value = true
}

async function onContextDelete(): Promise<void> {
  const row = contextRecord.value
  if (!row) return
  const ok = await confirm({
    title: t('app.time.editor.deleteTitle'),
    description: t('app.time.editor.deleteBody'),
    confirmLabel: t('app.time.editor.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteTimeRecord(row.id)
    invalidate()
    if (selected.value?.id === row.id) selected.value = null
  } catch (error) {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  }
}

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

const patchTimes = useMutation({
  mutationFn: ({ id, start, end }: { id: number; start: string; end: string | null }) =>
    patchTimeRecord(id, { started_at: start, ended_at: end }),
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

const records = computed(() => recordsQuery.data.value ?? [])
// 日列表可能仍是缓存或上一日的占位数据。按搜索命中的编号读取一次详情。
watch(
  () => route.query.id,
  async (id, _, onCleanup) => {
    if (
      typeof id !== 'string' ||
      !/^[1-9]\d*$/.test(id) ||
      !Number.isSafeInteger(Number(id)) ||
      route.query.new
    )
      return
    const previousRecord = selected.value
    const previousDraft = draft.value
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      // 再次命中正在编辑的记录时，保留原对象和编辑器草稿。
      if (String(previousRecord?.id) === id) return
      const record = await fetchTimeRecord(Number(id), controller.signal)
      if (
        !controller.signal.aborted &&
        selected.value === previousRecord &&
        draft.value === previousDraft
      )
        await openRecord(record)
    } catch (error) {
      if (!controller.signal.aborted) {
        toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
      }
    } finally {
      if (!controller.signal.aborted)
        void router.replace({ query: { ...route.query, id: undefined } })
    }
  },
  { immediate: true },
)

const dayStarts = computed(() =>
  Array.from({ length: rangeMode.value === 'week' ? 7 : 1 }, (_, index) => {
    const ymd = rangeMode.value === 'week' ? addDaysYmd(weekStartYmd.value, index) : date.value
    return Date.parse(dayBoundsIso(ymd, timeZone.value).start)
  }),
)

watch(
  () => route.query,
  (query) => {
    if (query.new === '1' || query.new === 'true') {
      void openCreateRunning()
      void router.replace({ query: omitNewQuery(query) })
    }
  },
  { immediate: true },
)

useHotkeys({
  create: () => void openCreateRunning(),
  escape: () => {
    if (selected.value == null && draft.value == null) return false
    void editorRef.value?.maybeClose()
    return true
  },
})
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 min-w-0 flex-1 flex-col">
    <header class="flex flex-wrap items-center justify-between gap-3 px-4 pt-4">
      <div class="flex items-center gap-2">
        <Button type="button" variant="outline" size="icon-sm" @click="stepDate(-1)">
          <ChevronLeft class="size-4" />
          <span class="sr-only">{{
            rangeMode === 'week' ? t('app.time.prevWeek') : t('app.time.prev')
          }}</span>
        </Button>
        <Popover v-model:open="pickerOpen">
          <PopoverTrigger as-child>
            <button
              type="button"
              class="text-content hover:text-accent-foreground text-lg font-semibold tabular-nums hover:underline"
              data-testid="time-view-date"
              :aria-label="t('app.time.jumpToDate')"
            >
              {{ headerTitle }}
            </button>
          </PopoverTrigger>
          <PopoverContent class="w-auto p-3" align="start">
            <NaturalDateInput v-model="pickerDate" @update:model-value="onPickerDate" />
          </PopoverContent>
        </Popover>
        <Button type="button" variant="outline" size="icon-sm" @click="stepDate(1)">
          <ChevronRight class="size-4" />
          <span class="sr-only">{{
            rangeMode === 'week' ? t('app.time.nextWeek') : t('app.time.next')
          }}</span>
        </Button>
        <Button
          v-if="!includesToday"
          type="button"
          variant="ghost"
          size="sm"
          @click="setDate(today)"
        >
          {{ t('app.time.today') }}
        </Button>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          class="ml-1 shrink-0"
          :model-value="rangeMode"
          :aria-label="t('app.time.rangeViews')"
          @update:model-value="(value) => value && setRangeMode(value as 'day' | 'week')"
        >
          <ToggleGroupItem value="day">{{ t('app.time.day') }}</ToggleGroupItem>
          <ToggleGroupItem value="week">{{ t('app.time.week') }}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div class="flex gap-1">
        <Button
          type="button"
          size="sm"
          :variant="tab === 'timeline' ? 'default' : 'ghost'"
          @click="setTab('timeline')"
        >
          {{ t('app.time.timeline') }}
        </Button>
        <Button
          type="button"
          size="sm"
          :variant="tab === 'report' ? 'default' : 'ghost'"
          @click="setTab('report')"
        >
          {{ t('app.time.report') }}
        </Button>
      </div>
    </header>
    <div class="px-4 py-3">
      <TimerBar />
    </div>
    <div class="relative flex min-h-0 min-w-0 flex-1">
      <div class="min-h-0 min-w-0 flex-1 overflow-auto px-4 pb-4">
        <TimeTimeline
          v-if="tab === 'timeline'"
          :day-starts="dayStarts"
          :records="records"
          :events="visibleEvents"
          :tasks="visibleTasks"
          :is-today="isToday"
          :selected-id="selected?.id ?? null"
          :draft="draft"
          @create="(start, end) => void openCreateDraft(start, end)"
          @patch="(id, start, end) => patchTimes.mutate({ id, start, end })"
          @select="openRecord($event)"
          @context="onContext"
        />
        <TimeReport v-else :start="bounds.start" :end="bounds.end" :events="visibleEvents" />
      </div>
      <TimeRecordEditor
        ref="editorRef"
        :record="selected"
        :draft="draft"
        :editing="editorEditing"
        :split="useSplitDetail"
        @close="closeEditor"
      />
    </div>
    <ItemContextMenu
      v-model:open="contextOpen"
      :x="contextPos.x"
      :y="contextPos.y"
      @details="contextRecord && openRecord(contextRecord)"
      @edit="contextRecord && openRecord(contextRecord, true)"
      @delete="onContextDelete"
    />
  </div>
</template>
