<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useQuickSource } from '@/components/shell/quickContext'
import ProjectPicker from '@/components/tasks/ProjectPicker.vue'
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useElementSize, useNow } from '@vueuse/core'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isApiError } from '@/api/client'
import { fetchEventOccurrences } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchTaskOccurrencesInWindow } from '@/components/calendar/taskCalendar'
import ResponsiveDetailPanel from '@/components/common/ResponsiveDetailPanel.vue'
import TimerHandoff from '@/components/time/TimerHandoff.vue'
import TimerConflicts from '@/components/time/TimerConflicts.vue'
import { plannedItems, recordLink, type TrackItem } from '@/components/time/timeTracks'
import { formatDateTimeLabel } from '@/lib/datetime'
import { useTimeDuration } from '@/composables/useTimeDuration'
import {
  deleteTimeRecord,
  fetchTimeRecord,
  fetchCalendarRecords,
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

const projectId = ref<number | null>(null)
watch(
  () => auth.user?.id,
  () => {
    projectId.value = null
  },
)
const timeZone = computed(() => auth.user?.default_tzid ?? 'UTC')
const weekStart = computed(() => auth.user?.week_start ?? 1)
const now = useNow({ interval: 1000 })
const today = computed(() => todayInZone(timeZone.value, now.value))
function validDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^[1-9]\d{3}-\d{2}-\d{2}$/.test(value)) return false
  try {
    return parseDate(value).year < 9999
  } catch {
    return false
  }
}
const date = computed(() => (validDate(route.query.date) ? route.query.date : today.value))
type Mode = 'day' | 'week' | 'month' | 'custom'
const rangeMode = computed((): Mode => {
  const mode = route.query.range
  return mode === 'week' || mode === 'month' || mode === 'custom' ? mode : 'day'
})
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

const from = computed(() => {
  if (rangeMode.value === 'week') return startOfWeekYmd(date.value)
  if (rangeMode.value === 'month') return parseDate(date.value).set({ day: 1 }).toString()
  return date.value
})
const lengthDays = computed(() => {
  if (rangeMode.value === 'week') return 7
  if (rangeMode.value === 'month')
    return parseDate(from.value).calendar.getDaysInMonth(parseDate(from.value))
  const days = Number(route.query.days)
  return rangeMode.value === 'custom' && Number.isInteger(days) && days >= 1 && days <= 3660
    ? days
    : 1
})
const until = computed(() => addDaysYmd(from.value, lengthDays.value - 1))
const bounds = computed(() => dayBoundsIso(from.value, timeZone.value, lengthDays.value))
const headerTitle = computed(() => {
  const label = (day: string) => formatCivilDateLabel(day, locale.value, timeZone.value)
  return lengthDays.value === 1
    ? from.value
    : t('app.time.weekRange', { start: label(from.value), end: label(until.value) })
})
const customOpen = ref(false)
const first = ref('')
const last = ref('')
watch(customOpen, (open) => {
  if (open) {
    first.value = from.value
    last.value = until.value
  }
})
const customDays = computed(() =>
  validDate(first.value) && validDate(last.value)
    ? (Date.parse(last.value) - Date.parse(first.value)) / 86400000 + 1
    : 0,
)
function setDate(ymd: string, mode = rangeMode.value, days = lengthDays.value) {
  if (!validDate(ymd)) return
  void router.replace({
    query: {
      ...route.query,
      id: undefined,
      date: ymd,
      range: mode === 'day' ? undefined : mode,
      days: mode === 'custom' ? String(days) : undefined,
    },
  })
}
function applyRange() {
  setDate(first.value, 'custom', customDays.value)
  customOpen.value = false
}
function stepDate(delta: number) {
  setDate(
    rangeMode.value === 'month'
      ? parseDate(from.value).add({ months: delta }).toString()
      : addDaysYmd(from.value, delta * lengthDays.value),
  )
}

function setTab(next: 'timeline' | 'report'): void {
  void router.replace({
    query: { ...route.query, tab: next === 'timeline' ? undefined : next },
  })
}

const eventsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.events.list({
      start: bounds.value.start,
      end: bounds.value.end,
      project_id: projectId.value ?? undefined,
    }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchEventOccurrences(
      { start: queryKey[1].start!, end: queryKey[1].end!, project_id: queryKey[1].project_id },
      signal,
    ),
  retry: 1,
})

const tasksQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: bounds.value.start,
      end: bounds.value.end,
      filters: { projectId: projectId.value },
      shape: 'occurrences',
      include_undated: false,
    }),
  ),
  queryFn: ({ queryKey, signal }) =>
    fetchTaskOccurrencesInWindow({ start: queryKey[1].start!, end: queryKey[1].end! }, signal, {
      includeUndated: false,
      projectId: projectId.value ?? undefined,
    }),
  retry: 1,
})

const recordsQuery = useQuery({
  meta: { syncReplaySafe: true },
  queryKey: computed(
    () =>
      [
        ...queryKeys.time.all,
        'calendar',
        {
          ...bounds.value,
          project_id: projectId.value ?? undefined,
          account: auth.user?.id,
          include_hidden: false,
        },
      ] as const,
  ),
  queryFn: ({ queryKey, signal }) => fetchCalendarRecords(queryKey[2], signal),
  enabled: computed(() => tab.value === 'timeline'),
  retry: 1,
})
const records = computed(() =>
  (recordsQuery.data.value ?? []).filter(
    (row) =>
      !row.linked_hidden &&
      (row.linked_collection_id == null || filters.isVisible(row.linked_collection_id)),
  ),
)
const visibleEvents = computed(() =>
  (eventsQuery.data.value ?? []).filter(
    (item) => !item.overlay_hidden && filters.isVisible(item.collection_id),
  ),
)
const visibleTasks = computed(() =>
  (tasksQuery.data.value ?? []).filter(
    (item) => !item.overlay_hidden && filters.isVisible(item.collection_id),
  ),
)
const plans = computed(() => plannedItems(visibleEvents.value, visibleTasks.value))
const planId = ref<string>()
const plan = computed(() => plans.value.find((row) => row.id === planId.value))
const related = computed(() =>
  plan.value?.link ? records.value.filter((row) => recordLink(row) === plan.value?.link) : [],
)
const linkedPlan = computed(() => {
  const link = selected.value && recordLink(selected.value)
  return link ? plans.value.find((item) => item.link === link) : undefined
})
const timeline = ref<InstanceType<typeof TimeTimeline>>()
const overview = ref(false)
const { format } = useTimeDuration()
const ready = computed(() =>
  [eventsQuery, tasksQuery, recordsQuery].every((q) => q.isSuccess.value),
)
const failed = computed(
  () =>
    [eventsQuery, tasksQuery].some((q) => q.isError.value) ||
    (tab.value === 'timeline' && recordsQuery.isError.value),
)
function retry() {
  for (const query of [eventsQuery, tasksQuery, recordsQuery])
    if (query.isError.value) void query.refetch()
}
function closePanel() {
  planId.value = undefined
  overview.value = false
}
watch([bounds, tab], closePanel)
async function showPlan(item: TrackItem, jump = false) {
  if (!(await confirmLeave())) return
  closeEditor()
  planId.value = item.id
  if (jump) timeline.value?.jump(item)
}
function locateRecord(row: TimeRecordOut) {
  timeline.value?.jump({ id: 'actual:' + row.id })
  void openRecord(row)
}
function stamp(iso: string) {
  return formatDateTimeLabel(iso, locale.value, timeZone.value)
}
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
  if (readOnly.value) return
  if (!(await confirmLeave())) return
  closePanel()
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
  if (!switching && editorRef.value?.isDirty()) return
  if (switching && !(await confirmLeave())) return
  closePanel()
  draft.value = null
  selected.value = record
  editorEditing.value = editing
}

function onContext(record: TimeRecordOut, event: MouseEvent): void {
  if (editorRef.value?.isDirty()) return
  contextRecord.value = record
  contextPos.value = { x: event.clientX, y: event.clientY }
  contextOpen.value = true
}

async function onContextDelete(): Promise<void> {
  const row = contextRecord.value
  if (!row || editorRef.value?.isDirty()) return
  const ok = await confirm({
    title: t('app.time.editor.deleteTitle'),
    description: t('app.time.editor.deleteBody'),
    confirmLabel: t('app.time.editor.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteTimeRecord(row.id, row.timer_version)
    invalidate()
    if (selected.value?.id === row.id) selected.value = null
  } catch (error) {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  }
}

function invalidate(): void {
  void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
}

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

// 首次展示、翻页和从报表返回时等待数据就绪再定位，局部刷新保留滚动。
const dayStarts = computed(() => {
  const start = parseDate(from.value)
  return Array.from({ length: lengthDays.value }, (_, index) =>
    start.add({ days: index }).toDate(timeZone.value).getTime(),
  )
})

watch(
  [() => route.query, readOnly],
  ([query, locked]) => {
    if (locked) return
    if (query.new === '1' || query.new === 'true') {
      void openCreateRunning()
      void router.replace({ query: omitNewQuery(query) })
    }
  },
  { immediate: true },
)

useQuickSource(() => ({ project: projectId.value }))
useHotkeys({
  escape: () => {
    if (!selected.value && !draft.value && (plan.value || overview.value)) {
      closePanel()
      return true
    }
    if (selected.value == null && draft.value == null) return false
    void editorRef.value?.maybeClose()
    return true
  },
})
</script>

<template>
  <div ref="layoutRef" class="flex h-full min-h-0 min-w-0 flex-1 flex-col">
    <header
      class="max-h-[32dvh] overflow-y-auto flex flex-wrap items-center justify-between gap-2 px-3 pt-2 md:px-4 md:pt-4"
    >
      <div class="flex min-w-0 flex-wrap items-center gap-1 md:gap-2">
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
              class="text-content hover:text-accent-foreground text-sm font-semibold tabular-nums hover:underline"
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
        <Button type="button" variant="ghost" size="sm" @click="setDate(today, 'day')">
          {{ t('app.time.today') }}
        </Button>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          class="ml-1 shrink-0"
          :model-value="rangeMode"
          :aria-label="t('app.time.rangeViews')"
          @update:model-value="(value) => value && setDate(date, value as Mode)"
        >
          <ToggleGroupItem value="day">{{ t('app.time.day') }}</ToggleGroupItem>
          <ToggleGroupItem value="week">{{ t('app.time.week') }}</ToggleGroupItem>
          <ToggleGroupItem value="month">{{ t('app.time.month') }}</ToggleGroupItem></ToggleGroup
        >
        <Popover v-model:open="customOpen">
          <PopoverTrigger as-child
            ><Button size="sm" :variant="rangeMode === 'custom' ? 'default' : 'outline'">{{
              t('app.time.custom')
            }}</Button></PopoverTrigger
          >
          <PopoverContent class="grid gap-3 text-sm">
            <label
              >{{ t('app.time.editor.start')
              }}<input v-model="first" class="block w-full" type="date"
            /></label>
            <label
              >{{ t('app.time.editor.end')
              }}<input v-model="last" class="block w-full" type="date" :min="first"
            /></label>
            <p v-if="customDays > 3660">{{ t('app.time.maxDays') }}</p>
            <Button :disabled="customDays < 1 || customDays > 3660" @click="applyRange">{{
              t('app.time.apply')
            }}</Button>
          </PopoverContent></Popover
        >
      </div>
      <div class="flex flex-wrap gap-1">
        <ProjectPicker v-model="projectId" filter />
        <Button size="sm" variant="outline" :disabled="readOnly" @click="openCreateRunning">{{
          t('app.time.editor.create')
        }}</Button>
        <Button
          v-if="!useSplitDetail && tab === 'timeline' && !draft && !selected"
          size="sm"
          variant="ghost"
          @click="overview = true"
          >{{ t('app.time.overview') }}</Button
        >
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
        <TimerHandoff
          v-if="auth.user"
          :key="'handoff-' + auth.user.id"
          :user-id="auth.user.id"
          :time-zone="timeZone"
        />
        <TimerConflicts
          v-if="auth.user"
          :key="auth.user.id"
          :user-id="auth.user.id"
          :time-zone="timeZone"
        />
      </div>
    </header>
    <div class="max-h-[32dvh] overflow-auto px-4 py-1 md:py-3">
      <TimerBar />
    </div>
    <div class="relative flex min-h-0 min-w-0 flex-1">
      <div class="min-h-0 min-w-0 flex-1 overflow-auto px-2 pb-2 md:px-4">
        <div v-if="failed" class="absolute inset-x-0 top-0 z-20 bg-surface p-2" role="alert">
          {{ t('common.error.generic') }}
          <Button @click="retry">{{ t('common.action.retry') }}</Button>
        </div>
        <div
          v-if="tab === 'timeline' && !ready && !failed"
          class="text-content-muted bg-surface absolute z-20 p-3 text-sm"
          role="status"
        >
          {{ t('common.loading') }}
        </div>
        <TimeTimeline
          ref="timeline"
          v-if="tab === 'timeline'"
          :day-starts="dayStarts"
          :plans="plans"
          :records="records"
          :ready="ready"
          :selected-id="selected?.id ?? null"
          :plan-id="planId"
          :draft="draft"
          @create="openCreateDraft"
          @plan="showPlan"
          @select="openRecord"
          @context="onContext"
        />
        <TimeReport
          v-else
          :project-id="projectId ?? undefined"
          :start="bounds.start"
          :end="bounds.end"
          :events="visibleEvents"
          @locate="openRecord"
        />
      </div>
      <ResponsiveDetailPanel
        :open="tab === 'timeline' && !selected && !draft && (useSplitDetail || overview || !!plan)"
        :split="useSplitDetail"
        :aria-label="plan?.title || t('app.time.overview')"
        @update:open="closePanel"
      >
        <div class="flex min-h-0 flex-col gap-4 overflow-auto p-5 text-sm">
          <div class="flex items-center justify-between">
            <h2 class="text-content font-semibold">
              {{ plan ? t('app.time.planned') : t('app.time.overview') }}
            </h2>
            <Button v-if="plan || !useSplitDetail" size="sm" variant="ghost" @click="closePanel">{{
              t('common.action.close')
            }}</Button>
          </div>
          <p class="text-content-muted">{{ headerTitle }}</p>
          <template v-if="plan?.plan">
            <h3 class="break-words text-xl font-semibold">
              {{ plan.title || t('app.time.untitled') }}
            </h3>
            <p>
              {{ stamp(new Date(plan.start).toISOString())
              }}<template v-if="plan.end > plan.start">
                – {{ stamp(new Date(plan.end).toISOString()) }}</template
              >
            </p>
            <p class="text-content-muted">
              {{ plan.plan.collection_name }}
              <template v-if="plan.end > plan.start">
                · {{ format(plan.end - plan.start) }}</template
              >
            </p>
            <p class="break-words">{{ plan.tags.map((tag) => '#' + tag).join(' ') }}</p>
            <h3 class="border-border-subtle border-t pt-4 font-semibold">
              {{ t('app.time.reportPage.records') }}
            </h3>
            <p v-if="!ready">{{ failed ? t('common.error.generic') : t('common.loading') }}</p>
            <p v-else-if="!plan.link">{{ t('app.time.series') }}</p>
            <p v-else-if="!related.length">{{ t('app.time.noRecords') }}</p>
            <Button
              v-for="row in related"
              :key="row.id"
              variant="outline"
              class="h-auto flex-col items-start whitespace-normal text-left"
              @click="locateRecord(row)"
            >
              <span class="w-full break-words">{{
                row.description || row.linked_summary || t('app.time.untitled')
              }}</span>
              <span class="text-content-muted text-xs"
                >{{ stamp(row.started_at) }} –
                {{ row.ended_at ? stamp(row.ended_at) : t('app.time.running') }}</span
              >
            </Button>
          </template>
          <TimeReport
            v-else-if="ready"
            :start="bounds.start"
            :end="bounds.end"
            :events="visibleEvents"
            :overview="records"
            @locate="locateRecord"
          />
          <p v-else-if="!failed">{{ t('common.loading') }}</p>
        </div>
      </ResponsiveDetailPanel>
      <TimeRecordEditor
        ref="editorRef"
        :record="selected"
        :draft="draft"
        :editing="editorEditing"
        :split="useSplitDetail"
        @close="closeEditor"
      >
        <template #linked v-if="selected">
          <Button
            v-if="linkedPlan"
            variant="outline"
            class="h-auto justify-start whitespace-normal text-left"
            @click="showPlan(linkedPlan, true)"
            >{{ t('app.time.planned') }} · {{ linkedPlan.title }} ·
            {{ stamp(new Date(linkedPlan.start).toISOString()) }}</Button
          >
          <p v-else-if="selected.linked_summary" class="text-content-muted">
            {{ selected.linked_summary }}
            {{ selected.linked_resource_id == null ? t('app.time.sourceDeleted') : '' }}
          </p>
          <p v-else>{{ t('app.time.reportPage.unlinked') }}</p>
          <p class="text-content-muted">
            {{
              format(
                (selected.ended_at ? Date.parse(selected.ended_at) : now.getTime()) -
                  Date.parse(selected.started_at),
              )
            }}
          </p>
        </template>
      </TimeRecordEditor>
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
