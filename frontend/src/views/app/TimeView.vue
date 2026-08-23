<script setup lang="ts">
import { computed, ref } from 'vue'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'

import { isApiError } from '@/api/client'
import { fetchEventOccurrences } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import { fetchTasks } from '@/api/tasks'
import {
  createTimeRecord,
  deleteTimeRecord,
  fetchTimeRecords,
  patchTimeRecord,
  type TimeRecordOut,
} from '@/api/time'
import ItemContextMenu from '@/components/common/ItemContextMenu.vue'
import TimeRecordEditor from '@/components/time/TimeRecordEditor.vue'
import TimeReport from '@/components/time/TimeReport.vue'
import TimeTimeline from '@/components/time/TimeTimeline.vue'
import TimerBar from '@/components/time/TimerBar.vue'
import { Button } from '@/components/ui/button'
import { addDaysYmd, dayBoundsIso, todayInZone } from '@/lib/datetime'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useAuthStore } from '@/stores/auth'
import { confirm } from '@/composables/useConfirm'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const auth = useAuthStore()
const filters = useCalendarFilterStore()
const toasts = useToast()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()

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

async function openRecord(record: TimeRecordOut, editing = false): Promise<void> {
  if (selected.value != null && selected.value.id !== record.id) {
    if (!(await confirmLeave())) return
  }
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

const create = useMutation({
  mutationFn: ({ start, end }: { start: string; end: string }) =>
    createTimeRecord({ description: '', started_at: start, ended_at: end }),
  onSuccess: invalidate,
  onError: (error) => {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  },
})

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
</script>

<template>
  <div class="flex h-full min-h-0 flex-col gap-4 p-4">
    <header class="flex flex-wrap items-center justify-between gap-3">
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
    <TimerBar />
    <TimeTimeline
      v-if="tab === 'timeline'"
      class="min-h-0 flex-1"
      :day-start-ms="dayStartMs"
      :records="records"
      :events="visibleEvents"
      :tasks="visibleTasks"
      :is-today="isToday"
      @create="(start, end) => create.mutate({ start, end })"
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
    <TimeRecordEditor
      ref="editorRef"
      :record="selected"
      :editing="editorEditing"
      @close="selected = null"
    />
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
