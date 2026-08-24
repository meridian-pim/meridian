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
import { deleteTimeRecord, fetchTimeRecords, patchTimeRecord, type TimeRecordOut } from '@/api/time'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import { omitNewQuery } from '@/components/shell/createNav'
import TimeRecordEditor from '@/components/time/TimeRecordEditor.vue'
import TimeReport from '@/components/time/TimeReport.vue'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import TimerBar from '@/components/time/TimerBar.vue'
import { Button } from '@/components/ui/button'
import { addDaysYmd, dayBoundsIso, todayInZone } from '@/lib/datetime'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useAuthStore } from '@/stores/auth'
import { confirm } from '@/composables/useConfirm'
import { useHotkeys } from '@/composables/useHotkeys'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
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
const today = computed(() => todayInZone(timeZone.value))
const date = computed(() => {
  const raw = typeof route.query.date === 'string' ? route.query.date : ''
  return /^\d{4}-\d{2}-\d{2}$/.test(raw) ? raw : today.value
})
const tab = computed(() => (route.query.tab === 'report' ? 'report' : 'timeline'))
const bounds = computed(() => dayBoundsIso(date.value, timeZone.value))
const isToday = computed(() => date.value === today.value)

function setDate(ymd: string): void {
  void router.replace({ query: { ...route.query, date: ymd === today.value ? undefined : ymd } })
}

function setTab(next: 'timeline' | 'report'): void {
  void router.replace({
    query: { ...route.query, tab: next === 'timeline' ? undefined : next },
  })
}

const eventsQuery = useQuery({
  queryKey: computed(() => queryKeys.events.list({ start: bounds.value.start, end: bounds.value.end })),
  queryFn: ({ signal }) =>
    fetchEventOccurrences({ start: bounds.value.start, end: bounds.value.end }, signal),
  placeholderData: keepPreviousData,
})

const tasksQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.tasks.list({
      view: 'all',
      start: bounds.value.start,
      end: bounds.value.end,
      filters: {},
    }),
  ),
  queryFn: ({ signal }) =>
    fetchTasks({ view: 'all', start: bounds.value.start, end: bounds.value.end, limit: 200 }, signal),
  placeholderData: keepPreviousData,
})

const recordsQuery = useQuery({
  queryKey: computed(() =>
    queryKeys.time.list({ start: bounds.value.start, end: bounds.value.end }),
  ),
  queryFn: ({ signal }) =>
    fetchTimeRecords({ start: bounds.value.start, end: bounds.value.end }, signal),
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
  const switching = draft.value != null || (selected.value != null && selected.value.id !== record.id)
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
const dayStartMs = computed(() => Date.parse(bounds.value.start))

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
        <Button type="button" variant="outline" size="icon-sm" @click="setDate(addDaysYmd(date, -1))">
          <ChevronLeft class="size-4" />
          <span class="sr-only">{{ t('app.time.prev') }}</span>
        </Button>
        <h1 class="text-content text-lg font-semibold tabular-nums">{{ date }}</h1>
        <Button type="button" variant="outline" size="icon-sm" @click="setDate(addDaysYmd(date, 1))">
          <ChevronRight class="size-4" />
          <span class="sr-only">{{ t('app.time.next') }}</span>
        </Button>
        <Button v-if="!isToday" type="button" variant="ghost" size="sm" @click="setDate(today)">
          {{ t('app.time.today') }}
        </Button>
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
          :day-start-ms="dayStartMs"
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
        <TimeReport
          v-else
          :start="bounds.start"
          :end="bounds.end"
          :events="visibleEvents"
        />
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
