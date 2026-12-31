<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import ProjectPicker from '@/components/tasks/ProjectPicker.vue'
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventCreateIn, EventOccurrenceOut, EventOut, RecurrenceScope } from '@/api/events'
import { fetchEvent } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import { DrawerFooter, DrawerHeader } from '@/components/ui/drawer'
import { Spinner } from '@/components/ui/spinner'
import { useUnsavedPrompt } from '@/composables/useUnsavedGuard'
import { focusFirstInvalid } from '@/lib/focusInvalid'

import EventEditorFields from './EventEditorFields.vue'
import type { EventEditorDraft } from './eventForm'
import { copyAlarms } from '@/lib/alarms'
import { buildEventPatch } from './eventPatch'
import {
  dateTimeLocalToIso,
  exclusiveEndToInclusive,
  inclusiveEndToExclusive,
  isoToDateInput,
  isoToDateTimeLocal,
} from './eventTime'
import { canOverlayEdit, isOverlayAddId } from './occurrence'
import { promptRecurrenceScopeIfNeeded } from './recurrenceScope'

export type { EventEditorDraft }

export interface EditorSavePayload {
  mode: 'create' | 'edit'
  resourceId: number | string | null
  etag: string | null
  body: ReturnType<typeof buildEventPatch> | EventCreateIn
  draft: EventEditorDraft
}

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  mode: 'create' | 'edit'
  resourceId: number | string | null
  occurrence: EventOccurrenceOut | null
  collections: Collection[]
  timeZone: string
  defaults?: Partial<EventEditorDraft>
  conflictDraft?: EventEditorDraft | null
  submitting?: boolean
  lockTimes?: boolean
  lockedTimeLabel?: string
  persist?: (payload: EditorSavePayload) => Promise<boolean>
}>()

const emit = defineEmits<{
  save: [payload: EditorSavePayload]
  dismiss: []
  history: []
  'draft-change': [draft: EventEditorDraft]
}>()

const { t } = useI18n()
const { confirmLeave } = useUnsavedPrompt()
const fieldsRef = ref<{ isReminderDirty: () => boolean; markReminderPristine: () => void } | null>(
  null,
)
const fieldErrors = ref<Record<string, string>>({})
const projectRevision = ref<string | null>(null)
const hydratedEtag = ref<string | null>(null)
const hydratedResourceId = ref<number | string | null>(null)
const fieldsOpenNonce = ref(0)
const localBusy = ref(false)
const saveBusy = computed(() => props.submitting === true || localBusy.value)

const form = reactive<EventEditorDraft>({
  summary: '',
  allDay: false,
  start: '',
  end: '',
  tzid: props.timeZone,
  calendarId: null,
  rrule: null,
  reminderMinutes: null,
  alarms: [],
  location: '',
  tags: [],
  description: '',
  status: 'CONFIRMED',
  priority: null,
})

const baseline = ref<EventEditorDraft | null>(null)

const enabled = computed(() => open.value && props.mode === 'edit' && props.resourceId !== null)

const eventQuery = useQuery({
  queryKey: computed(() => queryKeys.events.detail(props.resourceId ?? 0)),
  queryFn: ({ queryKey, signal }) => fetchEvent(queryKey[1], signal),
  meta: { syncReplaySafe: true },
  enabled,
})

const loaded = computed<EventOut | null>(() => eventQuery.data.value ?? null)

const reminderDirty = computed(() => fieldsRef.value?.isReminderDirty() === true)

function applyDraft(draft: EventEditorDraft): void {
  Object.assign(form, { ...draft, tags: [...draft.tags], alarms: copyAlarms(draft.alarms) })
}

function snapshot(): EventEditorDraft {
  return { ...form, tags: [...form.tags], alarms: copyAlarms(form.alarms) }
}

function draftFromOccurrence(occ: EventOccurrenceOut, tz: string): Partial<EventEditorDraft> {
  const allDay = occ.is_all_day
  const start = allDay
    ? isoToDateInput(occ.instance_start, tz)
    : isoToDateTimeLocal(occ.instance_start, tz)
  const rawEnd = occ.instance_end || occ.instance_start
  const end = allDay
    ? exclusiveEndToInclusive(isoToDateInput(rawEnd, tz), true, start)
    : isoToDateTimeLocal(rawEnd, tz)
  return {
    summary: occ.summary ?? '',
    allDay,
    start,
    end,
    calendarId: occ.collection_id,
    location: occ.location ?? '',
    tags: [...occ.tags],
    status: occ.status ?? 'CONFIRMED',
    priority: occ.priority ?? null,
  }
}

function draftFromEvent(event: EventOut, tz: string): EventEditorDraft {
  const allDay = event.time_type === 'date'
  const startIso = event.dtstart ?? ''
  const endIso = event.dtend ?? event.dtstart ?? ''
  return {
    summary: event.summary ?? '',
    allDay,
    start: allDay ? isoToDateInput(startIso, tz) : isoToDateTimeLocal(startIso, tz),
    end: allDay
      ? exclusiveEndToInclusive(isoToDateInput(endIso, tz), true, isoToDateInput(startIso, tz))
      : isoToDateTimeLocal(endIso, tz),
    tzid: event.tzid ?? tz,
    calendarId: event.collection_id,
    projectId: event.project_id ?? null,
    rrule: event.rrule,
    reminderMinutes: event.reminder_minutes,
    alarms: copyAlarms(event.alarms),
    location: event.location ?? '',
    tags: [...event.tags],
    description: event.description ?? '',
    status: event.status ?? 'CONFIRMED',
    priority: event.priority ?? null,
  }
}

function resetCreate(): void {
  projectRevision.value = null
  const firstWritable = props.collections.find((item) => !isReadonlyCollection(item))
  const firstAny = props.collections[0]
  applyDraft({
    summary: '',
    allDay: false,
    start: '',
    end: '',
    tzid: props.timeZone,
    projectId: null,
    calendarId: firstWritable?.id ?? firstAny?.id ?? null,
    rrule: null,
    reminderMinutes: null,
    alarms: [],
    location: '',
    tags: [],
    description: '',
    status: 'CONFIRMED',
    priority: null,
    ...props.defaults,
  })
  baseline.value = snapshot()
  hydratedEtag.value = null
  hydratedResourceId.value = null
  fieldsOpenNonce.value += 1
}

watch(
  () => form.calendarId,
  () => {
    if (
      props.mode === 'create' &&
      !props.collections.find((c) => c.id === form.calendarId)?.writable
    )
      form.projectId = null
  },
)
function eventDisplayZone(event: EventOut): string {
  return event.tzid ?? props.timeZone
}

function hydrateFromServer(): void {
  const event = loaded.value
  if (!event) return
  const zone = eventDisplayZone(event)
  const fromEvent = draftFromEvent(event, zone)
  const fromOcc = props.occurrence ? draftFromOccurrence(props.occurrence, zone) : {}
  applyDraft({ ...fromEvent, ...fromOcc, tzid: fromEvent.tzid, rrule: fromEvent.rrule })
  baseline.value = snapshot()
  hydratedEtag.value = event.etag
  projectRevision.value = event.project_revision ?? null
  hydratedResourceId.value = props.resourceId
  fieldErrors.value = {}
  void nextTick(() => fieldsRef.value?.markReminderPristine())
  fieldsOpenNonce.value += 1
}

function reloadFromServer(): void {
  if (loaded.value) hydrateFromServer()
}

function restoreConflictDraft(): void {
  if (!props.conflictDraft) return
  applyDraft({ ...props.conflictDraft, tags: [...props.conflictDraft.tags] })
}

const dirty = computed(() => {
  const base = baseline.value
  if (!base) return form.summary.length > 0
  return JSON.stringify(snapshot()) !== JSON.stringify(base) || reminderDirty.value
})

watch(
  () => [open.value, props.mode, props.resourceId, props.defaults] as const,
  () => {
    if (!open.value) return
    fieldErrors.value = {}
    if (props.mode === 'create') {
      resetCreate()
      return
    }
    if (loaded.value) hydrateFromServer()
  },
  { immediate: true },
)

watch(loaded, (event) => {
  if (!open.value || props.mode !== 'edit' || !event) return
  if (
    hydratedResourceId.value === props.resourceId &&
    event.etag === hydratedEtag.value &&
    (event.project_revision ?? null) === projectRevision.value
  )
    return
  if (hydratedResourceId.value === props.resourceId && dirty.value) {
    return
  }
  hydrateFromServer()
})

function isDirty(): boolean {
  return dirty.value
}

async function requestClose(): Promise<boolean> {
  if (saveBusy.value) return false
  if (!dirty.value) return true
  return confirmLeave({ isDirty, save })
}

async function onDismiss(): Promise<void> {
  if (await requestClose()) emit('dismiss')
}

function validate(): boolean {
  const errors: Record<string, string> = {}
  if (!form.summary.trim()) errors.summary = t('app.calendar.editor.titleRequired')
  if (form.calendarId === null) errors.calendarId = t('form.collection.placeholder')
  if (!form.start) errors.start = t('app.calendar.editor.start')
  if (!form.end) errors.end = t('app.calendar.editor.end')
  if (form.start && form.end) {
    const endTooSoon = form.allDay
      ? form.end.slice(0, 10) < form.start.slice(0, 10)
      : form.end <= form.start
    if (endTooSoon) errors.end = t('app.calendar.editor.endBeforeStart')
  }
  fieldErrors.value = errors
  const ok = Object.keys(errors).length === 0
  if (!ok) void nextTick(() => focusFirstInvalid())
  return ok
}

function toStartEnd(): { dtstart: string; dtend: string } {
  if (form.allDay) {
    return {
      dtstart: form.start.slice(0, 10),
      dtend: inclusiveEndToExclusive(form.end.slice(0, 10), true),
    }
  }
  return {
    dtstart: dateTimeLocalToIso(form.start, form.tzid),
    dtend: dateTimeLocalToIso(form.end, form.tzid),
  }
}

async function save(): Promise<boolean> {
  if (readOnly.value) return false
  if (saveBusy.value) return false
  if (!validate()) return false
  const times = toStartEnd()
  const draft = snapshot()
  let payload: EditorSavePayload
  if (props.mode === 'create') {
    if (form.calendarId === null) return false
    payload = {
      mode: 'create',
      resourceId: null,
      etag: null,
      draft,
      body: {
        calendar_id: form.calendarId,
        ...(form.projectId ? { project_id: form.projectId } : {}),
        summary: form.summary.trim(),
        dtstart: times.dtstart,
        dtend: times.dtend,
        time_type: form.allDay ? 'date' : 'zoned',
        tzid: form.allDay ? null : form.tzid,
        description: form.description || null,
        location: form.location || null,
        status: form.status || null,
        rrule: form.rrule,
        categories: form.tags,
        alarms: form.alarms,
        ...(form.priority != null ? { priority: form.priority } : {}),
      },
    }
  } else {
    const event = loaded.value
    if (!event || props.resourceId === null) return false
    const reminderChanged = fieldsRef.value?.isReminderDirty() === true
    const scopeResult = await promptRecurrenceScopeIfNeeded(event.is_recurring, {
      reminderSeriesOnly: reminderChanged,
      projectSeriesOnly: form.projectId !== baseline.value?.projectId,
    })
    if (scopeResult === null) return false
    if (saveBusy.value) return false
    const scope: RecurrenceScope = scopeResult === 'not-recurring' ? 'all' : scopeResult
    const base = baseline.value
    const body = buildEventPatch({
      summary: form.summary.trim() !== base?.summary ? form.summary.trim() : undefined,
      description:
        form.description !== (base?.description ?? '') ? form.description || null : undefined,
      location: form.location !== (base?.location ?? '') ? form.location || null : undefined,
      status: form.status !== (base?.status ?? 'CONFIRMED') ? form.status : undefined,
      priority: form.priority !== (base?.priority ?? null) ? form.priority : undefined,
      timeType:
        form.allDay !== base?.allDay || form.start !== base.start || form.end !== base.end
          ? form.allDay
            ? 'date'
            : 'zoned'
          : undefined,
      dtstart:
        form.start !== base?.start || form.allDay !== base.allDay ? times.dtstart : undefined,
      dtend: form.end !== base?.end || form.allDay !== base.allDay ? times.dtend : undefined,
      tzid:
        !form.allDay && form.tzid !== base?.tzid
          ? form.tzid
          : form.allDay && !base?.allDay
            ? null
            : undefined,
      rrule: form.rrule !== base?.rrule ? form.rrule : undefined,
      categories: JSON.stringify(form.tags) !== JSON.stringify(base?.tags) ? form.tags : undefined,
      calendarId: form.calendarId !== base?.calendarId ? form.calendarId : undefined,
      reminderDirty: fieldsRef.value?.isReminderDirty() === true,
      reminderMinutes: form.reminderMinutes,
      alarms: form.alarms,
      alarmComplexity: event.alarm_complexity,
      scope,
      recurrenceId: props.occurrence?.recurrence_id ?? null,
    })
    if (form.projectId !== base?.projectId) {
      body.project_id = form.projectId
      body.project_revision = projectRevision.value
    }
    if (reminderChanged && body.alarms === undefined) return false
    payload = {
      mode: 'edit',
      resourceId: props.resourceId,
      etag: event.etag,
      draft,
      body,
    }
  }
  localBusy.value = true
  try {
    if (props.persist) return await props.persist(payload)
    emit('save', payload)
    return true
  } catch {
    return false
  } finally {
    if (props.persist) localBusy.value = false
  }
}

function submit(): void {
  void save()
}

function onKeydown(event: KeyboardEvent): void {
  if (
    (event.metaKey || event.ctrlKey) &&
    (event.key === 'Enter' || event.key.toLowerCase() === 's')
  ) {
    event.preventDefault()
    void submit()
  }
}

const heading = computed(() =>
  props.mode === 'create'
    ? t('app.calendar.editor.createTitle')
    : t('app.calendar.editor.editTitle'),
)
const eventPending = computed(() => eventQuery.isPending.value)
const eventError = computed(() => eventQuery.isError.value)
const eventErrorMessage = computed(() =>
  eventQuery.error.value instanceof Error
    ? eventQuery.error.value.message
    : t('common.error.generic'),
)

const editorCollection = computed(() => {
  const collectionId =
    props.occurrence?.collection_id ?? loaded.value?.collection_id ?? form.calendarId
  if (collectionId == null) return undefined
  return props.collections.find((item) => item.id === collectionId)
})

const showOverlayEditHint = computed(() => {
  if (props.mode !== 'edit') return false
  const occ = props.occurrence
  if (occ && (occ.overlay === 'add' || isOverlayAddId(occ.id))) return true
  if (props.resourceId != null && isOverlayAddId(props.resourceId)) return true
  const collection = editorCollection.value
  if (collection == null || !isReadonlyCollection(collection)) return false
  return occ == null || canOverlayEdit(occ, collection)
})

watch(
  () => props.submitting,
  (value, wasSubmitting) => {
    if (wasSubmitting && !value) localBusy.value = false
  },
)

watch(open, (value) => {
  if (!value) localBusy.value = false
})

function applyCreateTimes(partial: Partial<EventEditorDraft>): void {
  Object.assign(form, partial)
}

watch(
  () => [form.start, form.end, form.allDay, form.tzid, open.value, props.mode] as const,
  () => {
    if (!open.value || props.mode !== 'create') return
    emit('draft-change', snapshot())
  },
)

defineExpose({ isDirty, save, requestClose, reloadFromServer, applyCreateTimes })
</script>

<template>
  <div class="flex h-full min-h-0 flex-col" data-testid="item-editor" @keydown="onKeydown">
    <DrawerHeader class="flex-row items-center">
      <h2 class="text-foreground font-semibold">{{ heading }}</h2>
      <Button type="button" variant="ghost" size="sm" class="ml-auto" @click="onDismiss">
        {{ t('common.action.close') }}
      </Button>
    </DrawerHeader>
    <div class="min-h-0 flex-1 overflow-auto px-4">
      <ListSkeleton v-if="mode === 'edit' && eventPending" :rows="6" />
      <ErrorState
        v-else-if="mode === 'edit' && eventError"
        :message="eventErrorMessage"
        @retry="eventQuery.refetch()"
      />
      <template v-else>
        <p
          v-if="showOverlayEditHint"
          class="text-content-muted mb-3 text-xs"
          data-testid="overlay-edit-hint"
        >
          {{ t('app.calendar.overlayEditHint') }}
        </p>
        <label
          v-if="mode === 'create' ? editorCollection?.writable : projectRevision"
          class="grid min-w-0 gap-1 text-sm"
          >{{ t('app.tasks.org.project') }}
          <ProjectPicker v-model="form.projectId" :disabled="readOnly || saveBusy" />
          <span v-if="loaded?.is_recurring" class="text-muted-foreground text-xs">{{
            t('app.tasks.org.wholeSeries')
          }}</span>
        </label>
        <EventEditorFields
          ref="fieldsRef"
          v-model:form="form"
          :field-errors="fieldErrors"
          :unsupported-alarm-count="loaded?.unsupported_alarm_count ?? 0"
          :conflict-draft="conflictDraft"
          :collections="collections"
          :open-nonce="fieldsOpenNonce"
          :lock-times="lockTimes"
          :locked-time-label="lockedTimeLabel"
          :lock-calendar="mode === 'edit'"
          :allow-readonly-calendars="mode === 'create'"
          @restore-conflict="restoreConflictDraft"
        />
      </template>
    </div>
    <DrawerFooter class="flex-row justify-end">
      <Button v-if="mode === 'edit'" type="button" variant="outline" @click="emit('history')">
        {{ t('app.calendar.editor.history') }}
      </Button>
      <Button type="button" variant="outline" @click="onDismiss">
        {{ t('common.action.cancel') }}
      </Button>
      <Button
        type="button"
        aria-keyshortcuts="Control+S Meta+S"
        :disabled="readOnly || saveBusy"
        :aria-busy="saveBusy"
        @click="submit"
      >
        <Spinner v-if="saveBusy" class="size-4" />
        {{
          showOverlayEditHint ? t('app.calendar.overlayInfo.savePersonal') : t('common.action.save')
        }}
      </Button>
    </DrawerFooter>
  </div>
</template>
