<script setup lang="ts">
import { computed, nextTick, reactive, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import type { EventCreateIn, EventOccurrenceOut, EventOut, RecurrenceScope } from '@/api/events'
import { fetchEvent } from '@/api/events'
import { queryKeys } from '@/api/queryKeys'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerFooter,
  DrawerHeader,
  DrawerTitle,
} from '@/components/ui/drawer'
import { confirm } from '@/composables/useConfirm'
import { focusFirstInvalid } from '@/lib/focusInvalid'
import { useUiStore } from '@/stores/ui'

import EventEditorFields from './EventEditorFields.vue'
import type { EventEditorDraft } from './eventForm'
import { buildEventPatch } from './eventPatch'
import {
  dateTimeLocalToIso,
  exclusiveEndToInclusive,
  inclusiveEndToExclusive,
  isoToDateInput,
  isoToDateTimeLocal,
} from './eventTime'
import { promptRecurrenceScopeIfNeeded } from './recurrenceScope'

export type { EventEditorDraft }

export interface EditorSavePayload {
  mode: 'create' | 'edit'
  resourceId: number | null
  etag: string | null
  body: ReturnType<typeof buildEventPatch> | EventCreateIn
  draft: EventEditorDraft
}

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  mode: 'create' | 'edit'
  resourceId: number | null
  occurrence: EventOccurrenceOut | null
  collections: Collection[]
  timeZone: string
  defaults?: Partial<EventEditorDraft>
  conflictDraft?: EventEditorDraft | null
}>()

const emit = defineEmits<{
  save: [payload: EditorSavePayload]
  history: []
}>()

const { t } = useI18n()
const ui = useUiStore()
const isMobile = useMediaQuery('(max-width: 767px)')
const fieldsRef = ref<{ isReminderDirty: () => boolean; markReminderPristine: () => void } | null>(
  null,
)
const fieldErrors = ref<Record<string, string>>({})

const form = reactive<EventEditorDraft>({
  summary: '',
  allDay: false,
  start: '',
  end: '',
  tzid: props.timeZone,
  calendarId: null,
  rrule: null,
  reminderMinutes: null,
  location: '',
  tags: [],
  description: '',
  status: 'CONFIRMED',
})

const baseline = ref<EventEditorDraft | null>(null)

const enabled = computed(() => open.value && props.mode === 'edit' && props.resourceId !== null)

const eventQuery = useQuery({
  queryKey: computed(() => queryKeys.events.detail(props.resourceId ?? 0)),
  queryFn: ({ signal }) => fetchEvent(props.resourceId ?? 0, signal),
  enabled,
})

const loaded = computed<EventOut | null>(() => eventQuery.data.value ?? null)

const moreOpen = computed({
  get: () => ui.expandedFormSections['event-more'] === true || hasAdvancedValues.value,
  set: (value: boolean) => ui.setFormSectionExpanded('event-more', value),
})

const hasAdvancedValues = computed(() => {
  return Boolean(
    form.location ||
      form.rrule ||
      form.reminderMinutes !== null ||
      form.tags.length > 0 ||
      form.description ||
      (form.status && form.status !== 'CONFIRMED'),
  )
})

const reminderDirty = computed(() => fieldsRef.value?.isReminderDirty() === true)
const alarmComplexity = computed(() => loaded.value?.alarm_complexity ?? 'none')

function applyDraft(draft: EventEditorDraft): void {
  Object.assign(form, { ...draft, tags: [...draft.tags] })
}

function snapshot(): EventEditorDraft {
  return { ...form, tags: [...form.tags] }
}

function draftFromOccurrence(occ: EventOccurrenceOut, tz: string): Partial<EventEditorDraft> {
  const allDay = occ.is_all_day
  const start = allDay
    ? isoToDateInput(occ.instance_start, tz)
    : isoToDateTimeLocal(occ.instance_start, tz)
  const rawEnd = occ.instance_end || occ.instance_start
  const end = allDay
    ? exclusiveEndToInclusive(isoToDateInput(rawEnd, tz), true)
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
      ? exclusiveEndToInclusive(isoToDateInput(endIso, tz), true)
      : isoToDateTimeLocal(endIso, tz),
    tzid: event.tzid ?? tz,
    calendarId: event.collection_id,
    rrule: event.rrule,
    reminderMinutes: event.reminder_minutes,
    location: event.location ?? '',
    tags: [...event.tags],
    description: event.description ?? '',
    status: event.status ?? 'CONFIRMED',
  }
}

function resetCreate(): void {
  const firstWritable = props.collections.find((item) => !isReadonlyCollection(item))
  applyDraft({
    summary: '',
    allDay: false,
    start: '',
    end: '',
    tzid: props.timeZone,
    calendarId: firstWritable?.id ?? null,
    rrule: null,
    reminderMinutes: null,
    location: '',
    tags: [],
    description: '',
    status: 'CONFIRMED',
    ...props.defaults,
  })
  baseline.value = snapshot()
}

watch(
  () => [open.value, props.mode, props.resourceId, loaded.value] as const,
  () => {
    if (!open.value) return
    fieldErrors.value = {}
    if (props.mode === 'create') {
      resetCreate()
      return
    }
    if (!loaded.value) return
    const fromEvent = draftFromEvent(loaded.value, props.timeZone)
    const fromOcc = props.occurrence ? draftFromOccurrence(props.occurrence, props.timeZone) : {}
    applyDraft({ ...fromEvent, ...fromOcc, tzid: fromEvent.tzid, rrule: fromEvent.rrule })
    baseline.value = snapshot()
    fieldsRef.value?.markReminderPristine()
  },
)

watch(
  () => props.conflictDraft,
  (draft) => {
    if (draft && open.value) applyDraft(draft)
  },
)

const dirty = computed(() => {
  const base = baseline.value
  if (!base) return form.summary.length > 0
  return JSON.stringify(snapshot()) !== JSON.stringify(base) || reminderDirty.value
})

async function requestClose(): Promise<void> {
  if (!dirty.value) {
    open.value = false
    return
  }
  const ok = await confirm({
    title: t('app.calendar.editor.unsavedTitle'),
    description: t('app.calendar.editor.unsavedBody'),
    confirmLabel: t('app.calendar.editor.discard'),
    destructive: true,
  })
  if (ok) open.value = false
}

function onOpenChange(next: boolean): void {
  if (next) {
    open.value = true
    return
  }
  void requestClose()
}

function validate(): boolean {
  const errors: Record<string, string> = {}
  if (!form.summary.trim()) errors.summary = t('app.calendar.quickAdd.placeholder')
  if (form.calendarId === null) errors.calendarId = t('form.collection.placeholder')
  if (!form.start) errors.start = t('app.calendar.editor.start')
  if (!form.end) errors.end = t('app.calendar.editor.end')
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

async function submit(): Promise<void> {
  if (!validate()) return
  const times = toStartEnd()
  const draft = snapshot()
  if (props.mode === 'create') {
    if (form.calendarId === null) return
    emit('save', {
      mode: 'create',
      resourceId: null,
      etag: null,
      draft,
      body: {
        calendar_id: form.calendarId,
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
        reminder_minutes: form.reminderMinutes,
      },
    })
    return
  }

  const event = loaded.value
  if (!event || props.resourceId === null) return
  const scopeResult = await promptRecurrenceScopeIfNeeded(event.is_recurring)
  if (scopeResult === null) return
  const scope: RecurrenceScope = scopeResult === 'not-recurring' ? 'all' : scopeResult
  const base = baseline.value
  emit('save', {
    mode: 'edit',
    resourceId: props.resourceId,
    etag: event.etag,
    draft,
    body: buildEventPatch({
      summary: form.summary.trim() !== base?.summary ? form.summary.trim() : undefined,
      description:
        form.description !== (base?.description ?? '') ? form.description || null : undefined,
      location: form.location !== (base?.location ?? '') ? form.location || null : undefined,
      status: form.status !== (base?.status ?? 'CONFIRMED') ? form.status : undefined,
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
      alarmComplexity: event.alarm_complexity,
      scope,
      recurrenceId: props.occurrence?.recurrence_id ?? null,
    }),
  })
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
</script>

<template>
  <Drawer v-if="isMobile" :open="open" @update:open="onOpenChange">
    <DrawerContent class="z-overlay flex max-h-[80dvh] flex-col">
      <DrawerHeader>
        <DrawerTitle>{{ heading }}</DrawerTitle>
        <DrawerDescription class="sr-only">{{ t('app.calendar.title') }}</DrawerDescription>
      </DrawerHeader>
      <div class="min-h-0 flex-1 overflow-auto px-4" @keydown="onKeydown">
        <ListSkeleton v-if="mode === 'edit' && eventPending" :rows="6" />
        <ErrorState
          v-else-if="mode === 'edit' && eventError"
          :message="eventErrorMessage"
          @retry="eventQuery.refetch()"
        />
        <EventEditorFields
          v-else
          ref="fieldsRef"
          v-model:form="form"
          v-model:more-open="moreOpen"
          :field-errors="fieldErrors"
          :alarm-complexity="alarmComplexity"
          :conflict-draft="conflictDraft"
          :collections="collections"
        />
      </div>
      <DrawerFooter>
        <Button v-if="mode === 'edit'" type="button" variant="outline" @click="emit('history')">
          {{ t('app.calendar.editor.history') }}
        </Button>
        <Button type="button" variant="outline" @click="requestClose">
          {{ t('common.action.cancel') }}
        </Button>
        <Button type="button" aria-keyshortcuts="Control+S Meta+S" @click="submit">
          {{ t('common.action.save') }}
        </Button>
      </DrawerFooter>
    </DrawerContent>
  </Drawer>

  <Dialog v-else :open="open" @update:open="onOpenChange">
    <DialogContent class="z-overlay w-full sm:max-w-xl" @keydown="onKeydown">
      <DialogHeader>
        <DialogTitle>{{ heading }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('app.calendar.title') }}</DialogDescription>
      </DialogHeader>
      <ListSkeleton v-if="mode === 'edit' && eventPending" :rows="6" />
      <ErrorState
        v-else-if="mode === 'edit' && eventError"
        :message="eventErrorMessage"
        @retry="eventQuery.refetch()"
      />
      <div v-else class="max-h-[70dvh] overflow-auto">
        <EventEditorFields
          ref="fieldsRef"
          v-model:form="form"
          v-model:more-open="moreOpen"
          :field-errors="fieldErrors"
          :alarm-complexity="alarmComplexity"
          :conflict-draft="conflictDraft"
          :collections="collections"
        />
      </div>
      <DialogFooter>
        <Button v-if="mode === 'edit'" type="button" variant="outline" @click="emit('history')">
          {{ t('app.calendar.editor.history') }}
        </Button>
        <Button type="button" variant="outline" @click="requestClose">
          {{ t('common.action.cancel') }}
        </Button>
        <Button type="button" aria-keyshortcuts="Control+S Meta+S" @click="submit">
          {{ t('common.action.save') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
