<script setup lang="ts">
import { ref, useId } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Collection } from '@/api/collections'
import {
  CollectionPicker,
  RecurrenceEditor,
  ReminderSelector,
  SmartTextInput,
  TagInput,
  TimezonePicker,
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
import type { AlarmComplexity } from '@/lib/reminder'
import { normalizeTagName } from '@/lib/tags'

import type { EventEditorDraft } from './eventForm'
import { eventFormTimesForAllDay, timePartOfFormTime } from './eventTime'
import { eventTimePresetValue, type EventTimePreset } from './eventTimePresets'

const form = defineModel<EventEditorDraft>('form', { required: true })

defineProps<{
  fieldErrors: Record<string, string>
  alarmComplexity: AlarmComplexity
  conflictDraft?: EventEditorDraft | null
  collections: Collection[]
}>()

const { t } = useI18n()
const reminderRef = ref<{ dirty: { value: boolean } | boolean; markPristine: () => void } | null>(
  null,
)
const summaryId = useId()
const startId = useId()
const endId = useId()
const locationId = useId()
const descriptionId = useId()
const statusId = useId()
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
  const value = eventTimePresetValue(preset, new Date(), form.value.tzid)
  form.value.allDay = false
  form.value.start = value.start
  form.value.end = value.end
}

defineExpose({ isReminderDirty, markReminderPristine })
</script>

<template>
  <div class="flex flex-col gap-3">
    <Collapsible v-if="conflictDraft" :default-open="true">
      <CollapsibleTrigger class="text-warning text-xs">
        {{ t('app.calendar.editor.yourChanges') }}
      </CollapsibleTrigger>
      <CollapsibleContent class="text-content-muted text-xs">
        {{ conflictDraft.summary }}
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
      :invalid="Boolean(fieldErrors.calendarId)"
      :described-by="fieldErrors.calendarId ? calendarErrorId : undefined"
    />
    <p v-if="fieldErrors.calendarId" :id="calendarErrorId" class="text-danger text-xs" role="alert">
      {{ fieldErrors.calendarId }}
    </p>
    <label class="flex items-center gap-2 text-sm">
      <Switch :model-value="form.allDay" @update:model-value="onAllDayChange($event === true)" />
      {{ t('app.calendar.editor.allDay') }}
    </label>
    <div class="grid gap-3 md:grid-cols-2">
      <div class="flex flex-col gap-1">
        <Label :for="startId">{{ t('app.calendar.editor.start') }}</Label>
        <Input
          :id="startId"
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
      <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('todayMorning')">
        {{ t('app.calendar.editor.todayMorning') }}
      </Button>
      <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('todayAfternoon')">
        {{ t('app.calendar.editor.todayAfternoon') }}
      </Button>
      <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('tomorrowMorning')">
        {{ t('app.calendar.editor.tomorrowMorning') }}
      </Button>
      <Button type="button" variant="ghost" size="xs" @click="applyTimePreset('tomorrowAfternoon')">
        {{ t('app.calendar.editor.tomorrowAfternoon') }}
      </Button>
    </div>
    <TimezonePicker v-if="!form.allDay" v-model="form.tzid" />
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
      <SmartTextInput
        :id="descriptionId"
        v-model="form.description"
        multiline
        :selected-tags="form.tags"
        @tag="addSmartTag"
        @remove-tag="removeSmartTag"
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
      <Label :for="statusId">{{ t('app.calendar.editor.status') }}</Label>
      <Select
        :model-value="form.status"
        @update:model-value="form.status = String($event ?? 'CONFIRMED')"
      >
        <SelectTrigger :id="statusId">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="CONFIRMED">{{ t('app.calendar.editor.statusConfirmed') }}</SelectItem>
          <SelectItem value="TENTATIVE">{{ t('app.calendar.editor.statusTentative') }}</SelectItem>
          <SelectItem value="CANCELLED">{{ t('app.calendar.editor.statusCancelled') }}</SelectItem>
        </SelectContent>
      </Select>
    </div>
  </div>
</template>
