<script setup lang="ts">
import { computed, defineAsyncComponent, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { Collection } from '@/api/collections'
import {
  CollectionPicker,
  RecurrenceEditor,
  ReminderSelector,
  SmartTextInput,
  TagInput,
  TimezonePicker,
  loadMarkdownEditor,
} from '@/components/form'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { isPriorityBand, priorityBand, priorityToIcal } from '@/components/tasks/priority'
import { searchMarkdownMentions } from '@/lib/markdown/searchMentions'
import type { AlarmComplexity } from '@/lib/reminder'
import { normalizeTagName } from '@/lib/tags'

import { addDaysYmd, formatCivilDateLabel } from './date'
import type { EventEditorDraft } from './eventForm'
import {
  convertDateTimeLocalBetweenZones,
  datePartOfFormTime,
  eventFormTimesForAllDay,
  timePartOfFormTime,
} from './eventTime'
import { eventTimePresetValueForDate, isYmdToday, type EventTimePreset } from './eventTimePresets'

const MarkdownEditor = defineAsyncComponent(() => loadMarkdownEditor())

const form = defineModel<EventEditorDraft>('form', { required: true })

const props = withDefaults(
  defineProps<{
    fieldErrors: Record<string, string>
    alarmComplexity: AlarmComplexity
    conflictDraft?: EventEditorDraft | null
    collections: Collection[]
    openNonce?: number
    lockTimes?: boolean
    lockedTimeLabel?: string
    lockCalendar?: boolean
    allowReadonlyCalendars?: boolean
  }>(),
  {
    openNonce: 0,
    lockTimes: false,
    lockedTimeLabel: '',
    lockCalendar: false,
    allowReadonlyCalendars: false,
  },
)

const emit = defineEmits<{
  'restore-conflict': []
}>()

const { t, locale } = useI18n()
const moreOpen = ref(false)

watch(
  () => props.openNonce,
  () => {
    moreOpen.value = true
  },
  { immediate: true },
)

const anchorYmd = computed(() => datePartOfFormTime(form.value.start))
const anchorIsToday = computed(() => isYmdToday(anchorYmd.value, form.value.tzid))
const nextDayLabel = computed(() => {
  const ymd = anchorYmd.value
  if (!ymd) return ''
  return formatCivilDateLabel(addDaysYmd(ymd, 1), locale.value)
})
const morningLabel = computed(() =>
  anchorIsToday.value ? t('app.calendar.editor.todayMorning') : t('app.calendar.editor.morning'),
)
const afternoonLabel = computed(() =>
  anchorIsToday.value
    ? t('app.calendar.editor.todayAfternoon')
    : t('app.calendar.editor.afternoon'),
)
const nextMorningLabel = computed(() =>
  anchorIsToday.value
    ? t('app.calendar.editor.tomorrowMorning')
    : t('app.calendar.editor.presetAt', { date: nextDayLabel.value, time: '09:00' }),
)
const nextAfternoonLabel = computed(() =>
  anchorIsToday.value
    ? t('app.calendar.editor.tomorrowAfternoon')
    : t('app.calendar.editor.presetAt', { date: nextDayLabel.value, time: '14:00' }),
)
const reminderRef = ref<{ dirty: { value: boolean } | boolean; markPristine: () => void } | null>(
  null,
)
const summaryId = useId()
const startId = useId()
const endId = useId()
const locationId = useId()
const descriptionId = useId()
const statusId = useId()
const priorityId = useId()
const calendarErrorId = useId()
const summaryErrorId = useId()
const startErrorId = useId()
const endErrorId = useId()

function isReminderDirty(): boolean {
  const exposed = reminderRef.value?.dirty
  if (typeof exposed === 'boolean') return exposed
  return exposed?.value === true
}

function markReminderPristine(): void {
  reminderRef.value?.markPristine()
}

function addSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || form.value.tags.some((item) => normalizeTagName(item) === normalized)) return
  form.value.tags = [...form.value.tags, name]
}

function removeSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  form.value.tags = form.value.tags.filter((item) => normalizeTagName(item) !== normalized)
}

const lastTimedClock = ref({ start: '09:00', end: '10:00' })

function onAllDayChange(next: boolean): void {
  if (next === form.value.allDay) return
  if (next) {
    const startClock = timePartOfFormTime(form.value.start)
    const endClock = timePartOfFormTime(form.value.end)
    if (startClock) lastTimedClock.value.start = startClock
    if (endClock) lastTimedClock.value.end = endClock
  }
  const converted = eventFormTimesForAllDay(
    form.value.start,
    form.value.end,
    next,
    lastTimedClock.value,
  )
  form.value.allDay = next
  form.value.start = converted.start
  form.value.end = converted.end
}

function applyTimePreset(preset: EventTimePreset): void {
  const ymd = datePartOfFormTime(form.value.start)
  if (!ymd) return
  const value = eventTimePresetValueForDate(preset, ymd)
  form.value.allDay = false
  form.value.start = value.start
  form.value.end = value.end
}

function onTzidChange(next: unknown): void {
  const toTzid = String(next ?? '').trim()
  if (!toTzid || toTzid === form.value.tzid) return
  if (!form.value.allDay) {
    const fromTzid = form.value.tzid
    if (form.value.start) {
      form.value.start = convertDateTimeLocalBetweenZones(form.value.start, fromTzid, toTzid)
    }
    if (form.value.end) {
      form.value.end = convertDateTimeLocalBetweenZones(form.value.end, fromTzid, toTzid)
    }
  }
  form.value.tzid = toTzid
}

const conflictCalendarName = computed(() => {
  const id = props.conflictDraft?.calendarId
  if (id == null) return ''
  return props.collections.find((item) => item.id === id)?.name ?? String(id)
})

function setPriorityBand(value: unknown): void {
  const band = String(value ?? 'none')
  form.value.priority = priorityToIcal(isPriorityBand(band) ? band : 'none')
}

function conflictReminderLabel(minutes: number | null): string {
  if (minutes === null) return t('form.reminder.none')
  if (minutes === 0) return t('form.reminder.onTime')
  if (minutes === 60) return t('form.reminder.hourBefore')
  if (minutes === 1440) return t('form.reminder.dayBefore')
  return t('form.reminder.minutesBefore', { n: minutes })
}

defineExpose({ isReminderDirty, markReminderPristine })
</script>

<template>
  <div class="flex flex-col gap-3">
    <Collapsible v-if="conflictDraft" :default-open="true">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="px-0">
          {{ t('app.calendar.editor.yourChanges') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent
        class="text-content-muted flex flex-col gap-1 text-xs"
        data-testid="event-conflict-stash"
      >
        <p>{{ t('app.calendar.editor.yourChangesHint') }}</p>
        <p>{{ t('app.calendar.quickAdd.placeholder') }}: {{ conflictDraft.summary }}</p>
        <p>{{ t('app.calendar.editor.start') }}: {{ conflictDraft.start }}</p>
        <p>{{ t('app.calendar.editor.end') }}: {{ conflictDraft.end }}</p>
        <p v-if="conflictDraft.allDay">{{ t('app.calendar.editor.allDay') }}</p>
        <p v-if="!conflictDraft.allDay">{{ t('form.timezone.label') }}: {{ conflictDraft.tzid }}</p>
        <p v-if="conflictDraft.location">
          {{ t('app.calendar.editor.location') }}: {{ conflictDraft.location }}
        </p>
        <p v-if="conflictDraft.description">
          {{ t('app.calendar.editor.description') }}: {{ conflictDraft.description }}
        </p>
        <p v-if="conflictDraft.tags.length">
          {{ t('form.tags.label') }}: {{ conflictDraft.tags.join(', ') }}
        </p>
        <p v-if="conflictDraft.calendarId !== null">
          {{ t('form.collection.label') }}: {{ conflictCalendarName }}
        </p>
        <p>
          {{ t('form.recurrence.label') }}:
          {{ conflictDraft.rrule || t('form.recurrence.none') }}
        </p>
        <p>
          {{ t('form.reminder.label') }}: {{ conflictReminderLabel(conflictDraft.reminderMinutes) }}
        </p>
        <p v-if="priorityBand(conflictDraft.priority) !== 'none'">
          {{ t('app.calendar.editor.priority') }}:
          {{ t(`app.tasks.priority.${priorityBand(conflictDraft.priority)}`) }}
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          class="mt-1 w-fit"
          data-testid="restore-conflict"
          @click="emit('restore-conflict')"
        >
          {{ t('app.calendar.editor.restoreChanges') }}
        </Button>
      </CollapsibleContent>
    </Collapsible>
    <div class="flex flex-col gap-1">
      <Label :for="summaryId">{{ t('app.calendar.quickAdd.placeholder') }}</Label>
      <SmartTextInput
        :id="summaryId"
        v-model="form.summary"
        :selected-tags="form.tags"
        :aria-invalid="Boolean(fieldErrors.summary)"
        :aria-describedby="fieldErrors.summary ? summaryErrorId : undefined"
        @tag="addSmartTag"
        @remove-tag="removeSmartTag"
      />
      <p v-if="fieldErrors.summary" :id="summaryErrorId" class="text-danger text-xs" role="alert">
        {{ fieldErrors.summary }}
      </p>
    </div>
    <CollectionPicker
      v-model="form.calendarId"
      kind="calendar"
      mode="write"
      :collections="collections"
      :allow-readonly-calendars="allowReadonlyCalendars"
      :disabled="lockCalendar"
      :invalid="Boolean(fieldErrors.calendarId)"
      :described-by="fieldErrors.calendarId ? calendarErrorId : undefined"
    />
    <p v-if="fieldErrors.calendarId" :id="calendarErrorId" class="text-danger text-xs" role="alert">
      {{ fieldErrors.calendarId }}
    </p>
    <p v-if="lockTimes" class="text-content-muted text-sm" data-testid="locked-time-label">
      {{ lockedTimeLabel }}
    </p>
    <template v-else>
      <label class="flex items-center gap-2 text-sm">
        <Switch :model-value="form.allDay" @update:model-value="onAllDayChange($event === true)" />
        {{ t('app.calendar.editor.allDay') }}
      </label>
      <div class="grid gap-3 md:grid-cols-2">
        <div class="flex flex-col gap-1">
          <Label :for="startId">{{ t('app.calendar.editor.start') }}</Label>
          <Input
            :id="startId"
            :key="form.allDay ? 'start-date' : 'start-datetime'"
            :type="form.allDay ? 'date' : 'datetime-local'"
            :model-value="form.start"
            :aria-invalid="Boolean(fieldErrors.start)"
            :aria-describedby="fieldErrors.start ? startErrorId : undefined"
            @update:model-value="form.start = String($event)"
          />
          <p v-if="fieldErrors.start" :id="startErrorId" class="text-danger text-xs" role="alert">
            {{ fieldErrors.start }}
          </p>
        </div>
        <div class="flex flex-col gap-1">
          <Label :for="endId">{{ t('app.calendar.editor.end') }}</Label>
          <Input
            :id="endId"
            :key="form.allDay ? 'end-date' : 'end-datetime'"
            :type="form.allDay ? 'date' : 'datetime-local'"
            :model-value="form.end"
            :aria-invalid="Boolean(fieldErrors.end)"
            :aria-describedby="fieldErrors.end ? endErrorId : undefined"
            @update:model-value="form.end = String($event)"
          />
          <p v-if="fieldErrors.end" :id="endErrorId" class="text-danger text-xs" role="alert">
            {{ fieldErrors.end }}
          </p>
        </div>
      </div>
      <div v-if="!form.allDay" class="flex flex-wrap items-center gap-1">
        <span class="text-content-muted mr-1 text-xs">{{
          t('app.calendar.editor.commonTimes')
        }}</span>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          data-testid="time-preset-morning"
          @click="applyTimePreset('todayMorning')"
        >
          {{ morningLabel }}
        </Button>
        <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('todayAfternoon')">
          {{ afternoonLabel }}
        </Button>
        <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('tomorrowMorning')">
          {{ nextMorningLabel }}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          @click="applyTimePreset('tomorrowAfternoon')"
        >
          {{ nextAfternoonLabel }}
        </Button>
      </div>
      <TimezonePicker
        v-if="!form.allDay"
        :model-value="form.tzid"
        @update:model-value="onTzidChange"
      />
    </template>
    <Collapsible v-model:open="moreOpen">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="px-0" data-testid="event-more">
          <ChevronDown class="size-4 transition-transform" :class="moreOpen && 'rotate-180'" />
          {{ t('app.calendar.editor.more') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="flex flex-col gap-3">
        <div class="flex flex-col gap-1">
          <Label :for="locationId">{{ t('app.calendar.editor.location') }}</Label>
          <Input
            :id="locationId"
            :model-value="form.location"
            @update:model-value="form.location = String($event)"
          />
        </div>
        <div class="flex flex-col gap-1">
          <Label :for="descriptionId">{{ t('app.calendar.editor.description') }}</Label>
          <MarkdownEditor
            :id="descriptionId"
            v-model="form.description"
            :search-mentions="searchMarkdownMentions"
          />
        </div>
        <TagInput v-model="form.tags" />
        <RecurrenceEditor v-model="form.rrule" />
        <ReminderSelector
          ref="reminderRef"
          v-model="form.reminderMinutes"
          :alarm-complexity="alarmComplexity"
        />
        <div class="flex flex-col gap-1">
          <Label :for="priorityId">{{ t('app.calendar.editor.priority') }}</Label>
          <Select :model-value="priorityBand(form.priority)" @update:model-value="setPriorityBand">
            <SelectTrigger :id="priorityId">
              <SelectValue>{{ t(`app.tasks.priority.${priorityBand(form.priority)}`) }}</SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">{{ t('app.tasks.priority.none') }}</SelectItem>
              <SelectItem value="high">{{ t('app.tasks.priority.high') }}</SelectItem>
              <SelectItem value="medium">{{ t('app.tasks.priority.medium') }}</SelectItem>
              <SelectItem value="low">{{ t('app.tasks.priority.low') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div class="flex flex-col gap-1">
          <Label :for="statusId">{{ t('app.calendar.editor.status') }}</Label>
          <Select
            :model-value="form.status"
            @update:model-value="form.status = String($event ?? 'CONFIRMED')"
          >
            <SelectTrigger :id="statusId">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="CONFIRMED">{{
                t('app.calendar.editor.statusConfirmed')
              }}</SelectItem>
              <SelectItem value="TENTATIVE">{{
                t('app.calendar.editor.statusTentative')
              }}</SelectItem>
              <SelectItem value="CANCELLED">{{
                t('app.calendar.editor.statusCancelled')
              }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </CollapsibleContent>
    </Collapsible>
  </div>
</template>
