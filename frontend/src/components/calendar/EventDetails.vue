<script setup lang="ts">
import { readOnly as offlineLocked } from '@/lib/offlineAccess'
import { computed, defineAsyncComponent, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import { fetchEvent, type EventOccurrenceOut } from '@/api/events'
import type { TaskOccurrenceOut } from '@/api/tasks'
import { queryKeys } from '@/api/queryKeys'
import LinkedText from '@/components/common/LinkedText.vue'
import ResourceComments from '@/components/common/ResourceComments.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { loadMarkdownBody } from '@/components/form/markdown'
import OverlayInfoSheet from '@/components/overlay/OverlayInfoSheet.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useTagColors } from '@/composables/useTagColors'
import { tagBadgeStyle } from '@/lib/tags'

import StartTimerButton from '@/components/time/StartTimerButton.vue'
import TrackedTimeSection from '@/components/time/TrackedTimeSection.vue'

const MarkdownBody = defineAsyncComponent(() => loadMarkdownBody())

import { canOverlayEdit, occurrenceEventId } from './occurrence'
import { formatEventWhen } from './eventTime'
import { taskCalendarEventId } from './taskCalendar'

type RelatedRow =
  | { kind: 'event'; occurrence: EventOccurrenceOut }
  | { kind: 'task'; occurrence: TaskOccurrenceOut }

const props = withDefaults(
  defineProps<{
    occurrence: EventOccurrenceOut
    collection?: Collection
    timeZone: string
    relatedEvents?: EventOccurrenceOut[]
    relatedTasks?: TaskOccurrenceOut[]
  }>(),
  { relatedEvents: () => [], relatedTasks: () => [] },
)

const emit = defineEmits<{
  edit: []
  delete: []
  copy: []
  history: []
  'overlay-cleared': []
  'related-event': [occurrence: EventOccurrenceOut]
  'related-task': [occurrence: TaskOccurrenceOut]
}>()
const { t, locale } = useI18n()
const { colorFor } = useTagColors()

const eventQuery = useQuery({
  queryKey: computed(() => queryKeys.events.detail(props.occurrence.id)),
  queryFn: ({ queryKey, signal }) => fetchEvent(queryKey[1], signal),
  meta: { syncReplaySafe: true },
})

const overlaySheetOpen = ref(false)
const readOnly = computed(() => (props.collection ? isReadonlyCollection(props.collection) : true))
const overlayEdit = computed(() => canOverlayEdit(props.occurrence, props.collection))
const overlayKind = computed(() => props.occurrence.overlay ?? 'none')
const showClearOverlay = computed(
  () => overlayKind.value !== 'none' || props.occurrence.overlay_hidden === true,
)
const overlayBadge = computed(() => {
  if (props.occurrence.overlay_hidden || overlayKind.value === 'hide') {
    return t('app.calendar.overlayBadgeHidden')
  }
  if (overlayKind.value === 'add') return t('app.calendar.overlayBadgeAdd')
  if (overlayKind.value === 'patch') return t('app.calendar.overlayBadge')
  return ''
})
const event = computed(() => eventQuery.data.value ?? null)
const pending = computed(() => eventQuery.isPending.value)
const error = computed(() => eventQuery.error.value)
const when = computed(() =>
  formatEventWhen(
    props.occurrence.instance_start,
    props.occurrence.instance_end,
    props.occurrence.is_all_day,
    props.timeZone,
    locale.value,
  ),
)
const relatedRows = computed<RelatedRow[]>(() => [
  ...props.relatedEvents.map((occurrence) => ({ kind: 'event' as const, occurrence })),
  ...props.relatedTasks.map((occurrence) => ({ kind: 'task' as const, occurrence })),
])

function relatedRowId(row: RelatedRow): string {
  return row.kind === 'event'
    ? occurrenceEventId(row.occurrence)
    : taskCalendarEventId(row.occurrence)
}

function relatedRowWhen(row: RelatedRow): string {
  if (row.kind === 'event') {
    return formatEventWhen(
      row.occurrence.instance_start,
      row.occurrence.instance_end,
      row.occurrence.is_all_day,
      props.timeZone,
      locale.value,
    )
  }
  const start = row.occurrence.instance_start ?? row.occurrence.due
  if (!start) return ''
  const allDay =
    row.occurrence.is_all_day ||
    row.occurrence.time_type === 'date' ||
    row.occurrence.instance_start === null
  return formatEventWhen(
    start,
    row.occurrence.instance_end ?? row.occurrence.due,
    allDay,
    props.timeZone,
    locale.value,
  )
}

function relatedRowKind(row: RelatedRow): string {
  return t(
    row.kind === 'event' ? 'app.calendar.details.relatedEvent' : 'app.calendar.details.relatedTask',
  )
}

function statusLabel(status: string): string {
  const key = status.toUpperCase()
  if (key === 'CONFIRMED') return t('app.calendar.editor.statusConfirmed')
  if (key === 'TENTATIVE') return t('app.calendar.editor.statusTentative')
  if (key === 'CANCELLED') return t('app.calendar.editor.statusCancelled')
  return status
}

const plannedMs = computed(() => {
  const start = Date.parse(props.occurrence.instance_start)
  const end = Date.parse(props.occurrence.instance_end)
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return null
  return end - start
})

function reminderLabel(): string {
  const loaded = event.value
  if (!loaded) return t('form.reminder.none')
  if (loaded.alarm_complexity === 'complex') return t('form.reminder.complexHint')
  if (loaded.reminder_minutes == null) return t('form.reminder.none')
  if (loaded.reminder_minutes === 0) return t('form.reminder.onTime')
  return t('form.reminder.minutesBefore', { n: loaded.reminder_minutes })
}

function onClearOverlay(): void {
  overlaySheetOpen.value = false
  emit('overlay-cleared')
}
</script>

<template>
  <ListSkeleton v-if="pending" :rows="5" />
  <ErrorState
    v-else-if="error"
    :message="error instanceof Error ? error.message : t('common.error.generic')"
    @retry="eventQuery.refetch()"
  />
  <div v-else-if="event" class="flex flex-col gap-4">
    <div class="flex items-start justify-between gap-3">
      <h3 class="text-content min-w-0 text-lg font-semibold break-words">
        <LinkedText :text="event.summary || t('app.calendar.untitled')" resource-kind="event" />
      </h3>
      <Lock
        v-if="readOnly"
        class="text-readonly size-4 shrink-0"
        :aria-label="t('app.calendar.readonlyLock')"
      />
    </div>
    <div
      v-if="showClearOverlay"
      class="flex flex-wrap items-center gap-2 text-sm"
      data-testid="overlay-badge"
    >
      <button
        type="button"
        class="text-content underline-offset-2 hover:underline"
        data-testid="overlay-layer"
        @click="overlaySheetOpen = true"
      >
        {{ t('app.calendar.overlayLayer') }}
      </button>
      <span v-if="overlayBadge" class="text-content-muted">{{ overlayBadge }}</span>
    </div>
    <OverlayInfoSheet
      v-model:open="overlaySheetOpen"
      i18n-prefix="app.calendar"
      :overlay="overlayKind"
      :overlay-hidden="occurrence.overlay_hidden"
      :current="{
        summary: occurrence.summary,
        location: occurrence.location,
        status: occurrence.status,
        description: event.description,
        start: occurrence.instance_start,
        end: occurrence.instance_end,
      }"
      :resource-id="occurrence.id"
      :collection-id="occurrence.collection_id"
      :uid="occurrence.uid"
      :etag="occurrence.etag"
      :recurrence-id="occurrence.recurrence_id"
      :is-all-day="occurrence.is_all_day"
      @cleared="onClearOverlay"
    />
    <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-sm">
      <dt class="text-content-muted">{{ t('app.calendar.details.time') }}</dt>
      <dd class="text-content tabular-nums">{{ when }}</dd>
      <template v-if="!occurrence.is_all_day && (event.tzid || occurrence.tzid)">
        <dt class="text-content-muted">{{ t('app.calendar.details.timezone') }}</dt>
        <dd class="text-content">{{ event.tzid || occurrence.tzid }}</dd>
      </template>
      <template v-if="collection">
        <dt class="text-content-muted">{{ t('app.calendar.preview.calendar') }}</dt>
        <dd class="text-content">{{ collection.name }}</dd>
      </template>
      <template v-if="event.location">
        <dt class="text-content-muted">{{ t('app.calendar.preview.location') }}</dt>
        <dd class="text-content">{{ event.location }}</dd>
      </template>
      <template v-if="event.status">
        <dt class="text-content-muted">{{ t('app.calendar.editor.status') }}</dt>
        <dd class="text-content">{{ statusLabel(event.status) }}</dd>
      </template>
      <dt class="text-content-muted">{{ t('app.calendar.details.rrule') }}</dt>
      <dd class="text-content break-all">{{ event.rrule || t('form.recurrence.none') }}</dd>
      <dt class="text-content-muted">{{ t('app.calendar.details.reminder') }}</dt>
      <dd class="text-content">{{ reminderLabel() }}</dd>
    </dl>
    <div v-if="event.tags.length" class="flex flex-wrap gap-1">
      <RouterLink
        v-for="tag in event.tags"
        :key="tag"
        :to="{ name: 'app-search', query: { kind: 'event', tag } }"
      >
        <Badge variant="secondary" :style="tagBadgeStyle(colorFor(tag))">#{{ tag }}</Badge>
      </RouterLink>
    </div>
    <div v-if="event.description" class="bg-surface-sunken text-content rounded-lg p-3 text-sm">
      <MarkdownBody :text="event.description" />
    </div>
    <ResourceComments target-type="event" :target-ref="occurrence.id" />
    <TrackedTimeSection :resource-id="event.id" :planned-ms="plannedMs" />
    <div class="flex flex-wrap gap-2">
      <StartTimerButton
        :resource-id="event.id"
        :description="event.summary || ''"
        :planned-duration-ms="plannedMs"
      />
      <Button type="button" :disabled="offlineLocked || !overlayEdit" @click="emit('edit')">
        {{ t('common.action.edit') }}
      </Button>
      <Button type="button" variant="ghost" @click="emit('history')">
        {{ t('common.action.history') }}
      </Button>
      <Button
        type="button"
        variant="destructive"
        :disabled="offlineLocked || !overlayEdit"
        @click="emit('delete')"
      >
        {{ t('common.action.delete') }}
      </Button>
      <Button type="button" variant="outline" @click="emit('copy')">
        {{ t('app.calendar.preview.copy') }}
      </Button>
    </div>
    <section
      v-if="relatedRows.length"
      class="flex flex-col gap-3 border-t border-border pt-4"
      data-testid="related-calendar-items"
    >
      <h4 class="text-content text-sm font-semibold">
        {{ t('app.calendar.details.relatedTitle') }}
      </h4>
      <ul class="flex flex-col gap-2">
        <li v-for="row in relatedRows" :key="`${row.kind}:${relatedRowId(row)}`">
          <button
            type="button"
            class="border-border hover:bg-surface-sunken flex w-full flex-col items-start gap-1 rounded-lg border p-3 text-left transition-colors"
            :data-testid="`related-${row.kind}-${relatedRowId(row)}`"
            @click="
              row.kind === 'event'
                ? emit('related-event', row.occurrence)
                : emit('related-task', row.occurrence)
            "
          >
            <span class="text-content flex w-full items-center gap-2 text-sm font-medium">
              <Badge variant="outline">{{ relatedRowKind(row) }}</Badge>
              <span class="min-w-0 truncate">
                {{ row.occurrence.summary || t('app.calendar.untitled') }}
              </span>
            </span>
            <span class="text-content-muted text-xs">{{ relatedRowWhen(row) }}</span>
            <span v-if="row.occurrence.collection_name" class="text-content-muted text-xs">
              {{ row.occurrence.collection_name }}
            </span>
          </button>
        </li>
      </ul>
    </section>
  </div>
</template>
