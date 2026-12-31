<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import ProjectPicker from '@/components/tasks/ProjectPicker.vue'
import { computed, defineAsyncComponent, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { TaskOccurrenceOut, TaskOut } from '@/api/tasks'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import { loadMarkdownEditor, TimezonePicker } from '@/components/form'
import RecurrenceEditor from '@/components/form/RecurrenceEditor.vue'
import AlarmManager from '@/components/form/AlarmManager.vue'
import TagInput from '@/components/form/TagInput.vue'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import StartTimerButton from '@/components/time/StartTimerButton.vue'
import TrackedTimeSection from '@/components/time/TrackedTimeSection.vue'
import {
  convertDateTimeLocalBetweenZones,
  eventFormTimesForAllDay,
  isoToDateTimeLocal,
  timePartOfFormTime,
} from '@/components/calendar/eventTime'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { calendarDateKey } from '@/components/tasks/dates'
import { sameTags, type TaskPatchDraft } from '@/components/tasks/patch'
import { priorityBand, priorityToIcal, type PriorityBand } from '@/components/tasks/priority'
import { focusFirstInvalid } from '@/lib/focusInvalid'
import { searchMarkdownMentions } from '@/lib/markdown/searchMentions'
import { normalizeTagName } from '@/lib/tags'
import { copyAlarms, type AlarmSpec } from '@/lib/alarms'
import { useAuthStore } from '@/stores/auth'
import type { AcceptableValue } from 'reka-ui'

const MarkdownEditor = defineAsyncComponent(() => loadMarkdownEditor())

const props = withDefaults(
  defineProps<{
    mode?: 'create' | 'edit'
    task?: TaskOut | null
    occurrence?: TaskOccurrenceOut | null
    writable?: boolean
    submitting?: boolean
    defaultProjectId?: number
    defaultCalendarId?: number | null
    recurrenceId?: string | null
    yourChanges?: Omit<TaskPatchDraft, 'scope'> | null
    showOverlayEditHint?: boolean
    createDefaults?: {
      allDay: boolean
      dtstart: string | null
      due: string | null
      tzid: string
    } | null
  }>(),
  {
    mode: 'edit',
    task: null,
    occurrence: null,
    writable: true,
    submitting: false,
    defaultCalendarId: null,
    recurrenceId: null,
    yourChanges: null,
    showOverlayEditHint: false,
    createDefaults: null,
  },
)

const emit = defineEmits<{
  save: [draft: Omit<TaskPatchDraft, 'scope'>]
  delete: []
  history: []
}>()

const { t } = useI18n()
const auth = useAuthStore()

const defaultTzid = computed(() => auth.user?.default_tzid ?? 'UTC')

const summary = ref('')
const description = ref('')
const dtstart = ref<string | null>(null)
const due = ref<string | null>(null)
const allDay = ref(true)
const tzid = ref('UTC')
const tags = ref<string[]>([])
const projectId = ref<number | null>(null)
const projectBase = ref<number | null>(null)
const projectRevision = ref<string | null>(null)
const calendarId = ref<number | null>(null)
const rrule = ref<string | null>(null)
const reminderMinutes = ref<number | null>(null)
const alarms = ref<AlarmSpec[]>([])
const priority = ref<PriorityBand>('none')
const percentComplete = ref(0)
const titleError = ref('')
const calendarError = ref('')

const moreOpen = ref(false)
const original = ref({
  summary: '' as string | null,
  description: '' as string | null,
  dtstart: null as string | null,
  dtstartRaw: null as string | null,
  due: null as string | null,
  dueRaw: null as string | null,
  allDay: true,
  tzid: null as string | null,
  timeType: null as TaskOut['time_type'] | null,
  tags: [] as string[],
  calendarId: 0,
  rrule: null as string | null,
  priority: null as number | null,
  percentComplete: null as number | null,
})

const startId = useId()
const endId = useId()
const lastTimedClock = ref({ start: '09:00', end: '10:00' })

const reminderRef = ref<{ dirty: boolean | { value: boolean }; markPristine: () => void } | null>(
  null,
)

const isCreate = computed(() => props.mode === 'create')
const canEdit = computed(() => props.writable || isCreate.value)
const alarmComplexity = computed(() => props.task?.alarm_complexity ?? 'none')

function reminderDirty(): boolean {
  const dirty = reminderRef.value?.dirty
  if (typeof dirty === 'boolean') return dirty
  return dirty?.value ?? false
}

function taskFormDate(
  iso: string | null | undefined,
  isAllDay: boolean,
  zone: string,
): string | null {
  if (!iso) return null
  if (isAllDay) return calendarDateKey(iso, true)
  return isoToDateTimeLocal(iso, zone)
}

function resetCreate(): void {
  const seeded = props.createDefaults
  summary.value = ''
  description.value = ''
  dtstart.value = seeded?.dtstart ?? null
  due.value = seeded?.due ?? null
  allDay.value = seeded?.allDay ?? true
  tzid.value = seeded?.tzid ?? defaultTzid.value
  tags.value = []
  calendarId.value = props.defaultCalendarId
  rrule.value = null
  reminderMinutes.value = null
  alarms.value = []
  priority.value = 'none'
  percentComplete.value = 0
  original.value = {
    summary: '',
    description: '',
    dtstart: seeded?.dtstart ?? null,
    dtstartRaw: null,
    due: seeded?.due ?? null,
    dueRaw: null,
    allDay: seeded?.allDay ?? true,
    tzid: seeded?.tzid ?? defaultTzid.value,
    timeType: null,
    tags: [],
    calendarId: props.defaultCalendarId ?? 0,
    rrule: null,
    priority: null,
    percentComplete: null,
  }
  titleError.value = ''
  calendarError.value = ''
  moreOpen.value = true
  void nextTick(() => reminderRef.value?.markPristine?.())
}

function resetFromTask(task: TaskOut): void {
  const isAllDay = task.time_type === 'date'
  const zone = task.tzid ?? defaultTzid.value
  summary.value = task.summary ?? ''
  description.value = task.description ?? ''
  dtstart.value = taskFormDate(task.dtstart, isAllDay, zone)
  due.value = taskFormDate(task.due, isAllDay, zone)
  allDay.value = isAllDay
  tzid.value = zone
  tags.value = [...task.tags]
  calendarId.value = task.collection_id
  rrule.value = task.rrule
  reminderMinutes.value = task.reminder_minutes
  alarms.value = copyAlarms(task.alarms)
  priority.value = priorityBand(task.priority)
  percentComplete.value = task.percent_complete ?? 0
  original.value = {
    summary: task.summary,
    description: task.description,
    dtstart: dtstart.value,
    dtstartRaw: task.dtstart,
    due: due.value,
    dueRaw: task.due,
    allDay: isAllDay,
    tzid: task.tzid,
    timeType: task.time_type,
    tags: [...task.tags],
    calendarId: task.collection_id,
    rrule: task.rrule,
    priority: task.priority,
    percentComplete: task.percent_complete,
  }
  titleError.value = ''
  calendarError.value = ''
  moreOpen.value = true
  void nextTick(() => reminderRef.value?.markPristine?.())
}

watch(
  () => [props.mode, props.task?.id, props.createDefaults] as const,
  () => {
    projectId.value = projectBase.value = isCreate.value
      ? (props.defaultProjectId ?? null)
      : (props.task?.project_id ?? null)
    projectRevision.value = props.task?.project_revision ?? null
    if (isCreate.value || !props.task) {
      resetCreate()
      return
    }
    resetFromTask(props.task)
  },
  { immediate: true, deep: true },
)

watch(
  () => props.defaultCalendarId,
  (id) => {
    if (!isCreate.value || calendarId.value != null || id == null) return
    calendarId.value = id
    original.value = { ...original.value, calendarId: id }
  },
)

function getDraft(): Omit<TaskPatchDraft, 'scope'> {
  return {
    summary: summary.value,
    originalSummary: original.value.summary,
    projectId: projectId.value,
    originalProjectId: projectBase.value,
    projectRevision: projectRevision.value,
    description: description.value,
    originalDescription: original.value.description,
    dtstart: dtstart.value,
    originalDtstart: original.value.dtstart,
    originalDtstartRaw: original.value.dtstartRaw,
    due: due.value,
    originalDue: original.value.due,
    originalDueRaw: original.value.dueRaw,
    allDay: allDay.value,
    originalAllDay: original.value.allDay,
    tzid: tzid.value,
    originalTzid: original.value.tzid,
    timeType: original.value.timeType,
    priority:
      priority.value === priorityBand(original.value.priority)
        ? original.value.priority
        : priorityToIcal(priority.value),
    originalPriority: original.value.priority,
    percentComplete: percentComplete.value,
    originalPercentComplete: original.value.percentComplete,
    tags: tags.value,
    originalTags: original.value.tags,
    calendarId: calendarId.value ?? props.task?.collection_id ?? original.value.calendarId,
    originalCalendarId: original.value.calendarId,
    rrule: rrule.value,
    originalRrule: original.value.rrule,
    reminderDirty: reminderDirty(),
    reminderMinutes: reminderMinutes.value,
    alarms: copyAlarms(alarms.value),
    alarmComplexity: alarmComplexity.value,
    recurrenceId: props.occurrence?.recurrence_id ?? props.recurrenceId ?? null,
  }
}

function isDirty(): boolean {
  if (projectId.value !== projectBase.value) return true
  if (isCreate.value) {
    return Boolean(
      summary.value.trim() ||
      description.value ||
      dtstart.value ||
      due.value ||
      !allDay.value ||
      tags.value.length ||
      rrule.value ||
      priority.value !== 'none' ||
      percentComplete.value !== 0 ||
      reminderDirty(),
    )
  }
  const draft = getDraft()
  if (draft.reminderDirty) return true
  if (draft.summary.trim() !== (draft.originalSummary ?? '').trim()) return true
  if ((draft.description || '') !== (draft.originalDescription ?? '')) return true
  if ((draft.dtstart ?? null) !== (draft.originalDtstart ?? null)) return true
  if ((draft.due ?? null) !== (draft.originalDue ?? null)) return true
  if (draft.allDay !== draft.originalAllDay) return true
  if (!draft.allDay && (draft.tzid ?? '') !== (draft.originalTzid ?? '')) return true
  if (draft.priority !== draft.originalPriority) return true
  if ((draft.percentComplete ?? 0) !== (draft.originalPercentComplete ?? 0)) return true
  if (draft.calendarId !== draft.originalCalendarId) return true
  if ((draft.rrule ?? null) !== (draft.originalRrule ?? null)) return true
  if (!sameTags(draft.tags, draft.originalTags)) return true
  return false
}

defineExpose({ getDraft, isDirty })

function conflictReminderLabel(minutes: number | null): string {
  if (minutes === null) return t('form.reminder.none')
  if (minutes === 0) return t('form.reminder.onTime')
  if (minutes === 60) return t('form.reminder.hourBefore')
  if (minutes === 1440) return t('form.reminder.dayBefore')
  return t('form.reminder.minutesBefore', { n: minutes })
}

function restoreFromYourChanges(): void {
  const stash = props.yourChanges
  if (!stash) return
  summary.value = stash.summary
  description.value = stash.description
  dtstart.value = stash.dtstart
  due.value = stash.due
  allDay.value = stash.allDay
  tzid.value = stash.tzid
  tags.value = [...stash.tags]
  calendarId.value = stash.calendarId
  rrule.value = stash.rrule
  reminderMinutes.value = stash.reminderMinutes
  alarms.value = copyAlarms(stash.alarms)
  priority.value = priorityBand(stash.priority)
  percentComplete.value = stash.percentComplete ?? 0
  moreOpen.value = true
}

function onAllDayChange(next: boolean): void {
  if (next === allDay.value) return
  if (next) {
    const startClock = timePartOfFormTime(dtstart.value ?? '')
    const endClock = timePartOfFormTime(due.value ?? '')
    if (startClock) lastTimedClock.value.start = startClock
    if (endClock) lastTimedClock.value.end = endClock
  }
  const converted = eventFormTimesForAllDay(
    dtstart.value ?? '',
    due.value ?? '',
    next,
    lastTimedClock.value,
  )
  allDay.value = next
  dtstart.value = converted.start || null
  due.value = converted.end || null
}

function onDtstartInput(value: string | number): void {
  dtstart.value = String(value) || null
}

function onDueInput(value: string | number): void {
  due.value = String(value) || null
}

function onTzidChange(next: unknown): void {
  const toTzid = String(next ?? '').trim()
  if (!toTzid || toTzid === tzid.value) return
  if (!allDay.value) {
    const fromTzid = tzid.value
    if (dtstart.value) {
      dtstart.value = convertDateTimeLocalBetweenZones(dtstart.value, fromTzid, toTzid)
    }
    if (due.value) {
      due.value = convertDateTimeLocalBetweenZones(due.value, fromTzid, toTzid)
    }
  }
  tzid.value = toTzid
}

function onSave(): void {
  if (readOnly.value) return
  if (!canEdit.value) return
  if (!summary.value.trim()) {
    titleError.value = t('app.tasks.form.titleRequired')
    void nextTick(() => focusFirstInvalid())
    return
  }
  if (calendarId.value == null) {
    calendarError.value = t('form.collection.placeholder')
    moreOpen.value = true
    void nextTick(() => focusFirstInvalid())
    return
  }
  titleError.value = ''
  calendarError.value = ''
  emit('save', getDraft())
}

function onPriority(value: AcceptableValue): void {
  if (typeof value !== 'string') return
  if (value === 'high' || value === 'medium' || value === 'low' || value === 'none') {
    priority.value = value
  }
}

function onPercent(value: string | number): void {
  const n = Number(value)
  percentComplete.value = Number.isFinite(n) ? Math.min(100, Math.max(0, Math.round(n))) : 0
}

function addSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || tags.value.some((item) => normalizeTagName(item) === normalized)) return
  tags.value = [...tags.value, name]
}

function removeSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  tags.value = tags.value.filter((item) => normalizeTagName(item) !== normalized)
}

function onKeydown(event: KeyboardEvent): void {
  if (
    (event.metaKey || event.ctrlKey) &&
    (event.key === 'Enter' || event.key.toLowerCase() === 's')
  ) {
    event.preventDefault()
    onSave()
  }
}
</script>

<template>
  <form class="flex flex-col gap-4" @submit.prevent="onSave" @keydown="onKeydown">
    <p v-if="!canEdit" class="text-content-muted text-xs">{{ t('app.tasks.form.readonly') }}</p>
    <p
      v-else-if="showOverlayEditHint"
      class="text-content-muted text-xs"
      data-testid="overlay-edit-hint"
    >
      {{ t('app.tasks.overlayEditHint') }}
    </p>
    <div class="flex flex-col gap-4" :class="!canEdit && 'pointer-events-none opacity-60'">
      <div class="flex flex-col gap-1">
        <Label for="task-title">{{ t('app.tasks.form.title') }}</Label>
        <SmartTextInput
          id="task-title"
          v-model="summary"
          :selected-tags="tags"
          :placeholder="t('app.tasks.form.titlePlaceholder')"
          :disabled="!canEdit"
          :aria-invalid="Boolean(titleError)"
          :aria-describedby="titleError ? 'task-title-error' : undefined"
          @tag="addSmartTag"
          @remove-tag="removeSmartTag"
        />
        <p v-if="titleError" id="task-title-error" class="text-danger text-xs" role="alert">
          {{ titleError }}
        </p>
      </div>
      <label class="flex items-center gap-2 text-sm">
        <Switch :model-value="allDay" @update:model-value="onAllDayChange($event === true)" />
        {{ t('app.tasks.form.allDay') }}
      </label>
      <div class="grid gap-3 md:grid-cols-2">
        <div class="flex flex-col gap-1">
          <Label :for="startId">{{ t('app.tasks.form.start') }}</Label>
          <Input
            :id="startId"
            data-testid="task-dtstart"
            :key="allDay ? 'task-start-date' : 'task-start-datetime'"
            :type="allDay ? 'date' : 'datetime-local'"
            :model-value="dtstart ?? ''"
            :disabled="!canEdit"
            @update:model-value="onDtstartInput"
          />
        </div>
        <div class="flex flex-col gap-1">
          <Label :for="endId">{{ t('app.tasks.form.end') }}</Label>
          <Input
            :id="endId"
            data-testid="task-due"
            :key="allDay ? 'task-due-date' : 'task-due-datetime'"
            :type="allDay ? 'date' : 'datetime-local'"
            :model-value="due ?? ''"
            :disabled="!canEdit"
            @update:model-value="onDueInput"
          />
        </div>
      </div>
      <TimezonePicker
        v-if="!allDay"
        :model-value="tzid"
        data-testid="task-tzid"
        @update:model-value="onTzidChange"
      />
      <label v-if="isCreate || projectRevision" class="grid min-w-0 gap-1 text-sm"
        >{{ t('app.tasks.org.project') }}<ProjectPicker v-model="projectId" :disabled="!canEdit" />
        <span v-if="task?.is_recurring" class="text-muted-foreground text-xs">{{
          t('app.tasks.org.wholeSeries')
        }}</span>
      </label>
      <Collapsible v-model:open="moreOpen">
        <CollapsibleTrigger as-child>
          <Button type="button" variant="ghost" size="sm" class="px-0" data-testid="task-more">
            <ChevronDown class="size-4 transition-transform" :class="moreOpen && 'rotate-180'" />
            {{ t('app.tasks.form.more') }}
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent class="flex flex-col gap-4">
          <CollectionPicker
            v-model="calendarId"
            kind="calendar"
            mode="write"
            component="VTODO"
            :disabled="!isCreate"
            :invalid="Boolean(calendarError)"
          />
          <p v-if="calendarError" class="text-danger text-xs" role="alert">{{ calendarError }}</p>
          <div class="flex flex-col gap-1">
            <Label for="task-priority">{{ t('app.tasks.form.priority') }}</Label>
            <Select :model-value="priority" :disabled="!canEdit" @update:model-value="onPriority">
              <SelectTrigger id="task-priority" class="w-full">
                <SelectValue>{{ t(`app.tasks.priority.${priority}`) }}</SelectValue>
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
            <Label for="task-percent">{{ t('app.tasks.form.percentComplete') }}</Label>
            <Input
              id="task-percent"
              type="number"
              min="0"
              max="100"
              :model-value="percentComplete"
              :disabled="!canEdit"
              @update:model-value="onPercent"
            />
          </div>
          <TagInput v-model="tags" />
          <div class="flex flex-col gap-1">
            <Label for="task-notes">{{ t('app.tasks.form.description') }}</Label>
            <MarkdownEditor
              id="task-notes"
              v-model="description"
              :placeholder="t('app.tasks.form.descriptionPlaceholder')"
              :disabled="!canEdit"
              :search-mentions="searchMarkdownMentions"
            />
          </div>
          <RecurrenceEditor v-model="rrule" />
          <AlarmManager
            ref="reminderRef"
            v-model="alarms"
            :timezone="tzid"
            :unsupported-count="task?.unsupported_alarm_count ?? 0"
            :disabled="!canEdit"
          />
        </CollapsibleContent>
      </Collapsible>
    </div>
    <Collapsible v-if="yourChanges" :default-open="true">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="px-0">
          <ChevronDown class="size-4" />
          {{ t('app.tasks.form.yourChanges') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent
        class="text-content-muted flex flex-col gap-1 text-xs"
        data-testid="task-conflict-stash"
      >
        <p>{{ t('app.tasks.form.yourChangesHint') }}</p>
        <p>{{ t('app.tasks.form.title') }}: {{ yourChanges.summary }}</p>
        <p v-if="yourChanges.dtstart">{{ t('app.tasks.form.start') }}: {{ yourChanges.dtstart }}</p>
        <p v-if="yourChanges.due">{{ t('app.tasks.form.end') }}: {{ yourChanges.due }}</p>
        <p v-if="yourChanges.description">
          {{ t('app.tasks.form.description') }}: {{ yourChanges.description }}
        </p>
        <p v-if="yourChanges.tags.length">
          {{ t('form.tags.label') }}: {{ yourChanges.tags.join(', ') }}
        </p>
        <p>
          {{ t('app.tasks.form.priority') }}:
          {{ t(`app.tasks.priority.${priorityBand(yourChanges.priority)}`) }}
        </p>
        <p>{{ t('app.tasks.form.percentComplete') }}: {{ yourChanges.percentComplete ?? 0 }}</p>
        <p>{{ t('form.collection.label') }}: {{ yourChanges.calendarId }}</p>
        <p>
          {{ t('form.recurrence.label') }}: {{ yourChanges.rrule || t('form.recurrence.none') }}
        </p>
        <p>
          {{ t('form.reminder.label') }}: {{ conflictReminderLabel(yourChanges.reminderMinutes) }}
        </p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          class="mt-1 w-fit"
          data-testid="restore-conflict"
          @click="restoreFromYourChanges"
        >
          {{ t('app.tasks.form.restoreChanges') }}
        </Button>
      </CollapsibleContent>
    </Collapsible>
    <TrackedTimeSection v-if="!isCreate && task" :resource-id="task.id" />
    <div class="flex flex-wrap items-center gap-2">
      <StartTimerButton
        v-if="!isCreate && task"
        :resource-id="task.id"
        :description="task.summary || ''"
      />
      <Button
        v-if="canEdit"
        type="submit"
        :disabled="submitting || readOnly"
        aria-keyshortcuts="Control+S Meta+S"
      >
        <Spinner v-if="submitting" class="size-4" />
        {{
          showOverlayEditHint
            ? t('app.calendar.overlayInfo.savePersonal')
            : t('app.tasks.form.save')
        }}
      </Button>
      <Button
        v-if="canEdit && !isCreate"
        type="button"
        variant="destructive"
        :disabled="submitting || readOnly"
        @click="emit('delete')"
      >
        {{ t('app.tasks.form.delete') }}
      </Button>
      <Button v-if="!isCreate" type="button" variant="ghost" @click="emit('history')">
        {{ t('app.tasks.form.history') }}
      </Button>
    </div>
  </form>
</template>
