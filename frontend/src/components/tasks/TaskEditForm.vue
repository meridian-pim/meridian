<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown } from '@lucide/vue'

import type { TaskOccurrenceOut, TaskOut } from '@/api/tasks'
import CollectionPicker from '@/components/form/CollectionPicker.vue'
import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import RecurrenceEditor from '@/components/form/RecurrenceEditor.vue'
import ReminderSelector from '@/components/form/ReminderSelector.vue'
import TagInput from '@/components/form/TagInput.vue'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { Label } from '@/components/ui/label'
import { Spinner } from '@/components/ui/spinner'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { calendarDateKey } from '@/components/tasks/dates'
import { priorityBand, priorityToIcal, type PriorityBand } from '@/components/tasks/priority'
import type { TaskPatchDraft } from '@/components/tasks/patch'
import { focusFirstInvalid } from '@/lib/focusInvalid'
import { useUiStore } from '@/stores/ui'
import { normalizeTagName } from '@/lib/tags'
import type { AcceptableValue } from 'reka-ui'

const props = defineProps<{
  task: TaskOut
  occurrence: TaskOccurrenceOut | null
  writable: boolean
  submitting: boolean
  yourChanges?: { summary: string; due: string | null; description: string } | null
}>()

const emit = defineEmits<{
  save: [draft: Omit<TaskPatchDraft, 'scope'>]
  delete: []
  history: []
}>()

const { t } = useI18n()
const ui = useUiStore()

const summary = ref('')
const description = ref('')
const due = ref<string | null>(null)
const tags = ref<string[]>([])
const calendarId = ref<number | null>(null)
const rrule = ref<string | null>(null)
const reminderMinutes = ref<number | null>(null)
const priority = ref<PriorityBand>('none')
const titleError = ref('')

const original = ref({
  summary: '' as string | null,
  description: '' as string | null,
  due: null as string | null,
  tags: [] as string[],
  calendarId: 0,
  rrule: null as string | null,
  priority: null as number | null,
})

const reminderRef = ref<{ dirty: boolean | { value: boolean }; markPristine: () => void } | null>(null)

const moreOpen = computed({
  get: () => ui.expandedFormSections.task ?? hasExtraValues.value,
  set: (value: boolean) => ui.setFormSectionExpanded('task', value),
})

const hasExtraValues = computed(() => {
  return Boolean(
    (props.task.description && props.task.description.length > 0) ||
      (props.task.tags && props.task.tags.length > 0) ||
      props.task.rrule ||
      (props.task.priority != null && props.task.priority !== 0) ||
      props.task.alarm_complexity !== 'none',
  )
})

function reminderDirty(): boolean {
  const dirty = reminderRef.value?.dirty
  if (typeof dirty === 'boolean') return dirty
  return dirty?.value ?? false
}

function resetFromTask(task: TaskOut): void {
  summary.value = task.summary ?? ''
  description.value = task.description ?? ''
  due.value = calendarDateKey(task.due, task.time_type === 'date')
  tags.value = [...task.tags]
  calendarId.value = task.collection_id
  rrule.value = task.rrule
  reminderMinutes.value = task.reminder_minutes
  priority.value = priorityBand(task.priority)
  original.value = {
    summary: task.summary,
    description: task.description,
    due: due.value,
    tags: [...task.tags],
    calendarId: task.collection_id,
    rrule: task.rrule,
    priority: task.priority,
  }
  titleError.value = ''
  void nextTick(() => reminderRef.value?.markPristine())
}

watch(
  () => props.task.id,
  () => resetFromTask(props.task),
  { immediate: true },
)

function getDraft(): Omit<TaskPatchDraft, 'scope'> {
  return {
    summary: summary.value,
    originalSummary: original.value.summary,
    description: description.value,
    originalDescription: original.value.description,
    due: due.value,
    originalDue: original.value.due,
    priority:
      priority.value === priorityBand(original.value.priority)
        ? original.value.priority
        : priorityToIcal(priority.value),
    originalPriority: original.value.priority,
    tags: tags.value,
    originalTags: original.value.tags,
    calendarId: calendarId.value ?? props.task.collection_id,
    originalCalendarId: original.value.calendarId,
    rrule: rrule.value,
    originalRrule: original.value.rrule,
    reminderDirty: reminderDirty(),
    reminderMinutes: reminderMinutes.value,
    alarmComplexity: props.task.alarm_complexity,
    recurrenceId: props.occurrence?.recurrence_id ?? null,
  }
}

function isDirty(): boolean {
  const draft = getDraft()
  if (draft.reminderDirty) return true
  if (draft.summary.trim() !== (draft.originalSummary ?? '').trim()) return true
  if ((draft.description || '') !== (draft.originalDescription ?? '')) return true
  if ((draft.due ?? null) !== (draft.originalDue ?? null)) return true
  if (draft.priority !== draft.originalPriority) return true
  if (draft.calendarId !== draft.originalCalendarId) return true
  if ((draft.rrule ?? null) !== (draft.originalRrule ?? null)) return true
  if (draft.tags.length !== draft.originalTags.length) return true
  return false
}

defineExpose({ getDraft, isDirty })

function onSave(): void {
  if (!props.writable) return
  if (!summary.value.trim()) {
    titleError.value = t('app.tasks.form.titleRequired')
    void nextTick(() => focusFirstInvalid())
    return
  }
  titleError.value = ''
  emit('save', getDraft())
}

function onPriority(value: AcceptableValue): void {
  if (typeof value !== 'string') return
  if (value === 'high' || value === 'medium' || value === 'low' || value === 'none') {
    priority.value = value
  }
}

function addSmartTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || tags.value.some((item) => normalizeTagName(item) === normalized)) return
  tags.value = [...tags.value, name]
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
    <p v-if="!writable" class="text-content-muted text-xs">{{ t('app.tasks.form.readonly') }}</p>
    <div class="flex flex-col gap-4" :class="!writable && 'pointer-events-none opacity-60'">
    <div class="flex flex-col gap-1">
      <Label for="task-title">{{ t('app.tasks.form.title') }}</Label>
      <SmartTextInput
        id="task-title"
        v-model="summary"
        :selected-tags="tags"
        show-selected-tags
        :placeholder="t('app.tasks.form.titlePlaceholder')"
        :disabled="!writable"
        :aria-invalid="Boolean(titleError)"
        :aria-describedby="titleError ? 'task-title-error' : undefined"
        @tag="addSmartTag"
      />
      <p v-if="titleError" id="task-title-error" class="text-danger text-xs" role="alert">{{ titleError }}</p>
    </div>
    <NaturalDateInput v-model="due" />
    <Collapsible v-model:open="moreOpen">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="gap-2 px-0">
          <ChevronDown class="size-4 transition-transform duration-base" :class="!moreOpen && '-rotate-90'" />
          {{ t('app.tasks.form.more') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="flex flex-col gap-4 pt-3">
        <CollectionPicker v-model="calendarId" kind="calendar" mode="write" />
        <RecurrenceEditor v-model="rrule" />
        <ReminderSelector
          ref="reminderRef"
          v-model="reminderMinutes"
          :alarm-complexity="task.alarm_complexity"
        />
        <TagInput v-model="tags" />
        <div class="flex flex-col gap-1">
          <Label for="task-priority">{{ t('app.tasks.form.priority') }}</Label>
          <Select :model-value="priority" :disabled="!writable" @update:model-value="onPriority">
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
          <Label for="task-notes">{{ t('app.tasks.form.description') }}</Label>
          <SmartTextInput
            id="task-notes"
            v-model="description"
            multiline
            :selected-tags="tags"
            :placeholder="t('app.tasks.form.descriptionPlaceholder')"
            :disabled="!writable"
            @tag="addSmartTag"
          />
        </div>
      </CollapsibleContent>
    </Collapsible>
    </div>
    <Collapsible v-if="yourChanges" :default-open="true">
      <CollapsibleTrigger as-child>
        <Button type="button" variant="ghost" size="sm" class="px-0">
          {{ t('app.tasks.form.yourChanges') }}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent class="text-content-muted flex flex-col gap-1 text-xs">
        <p>{{ t('app.tasks.form.yourChangesHint') }}</p>
        <p>{{ t('app.tasks.form.title') }}: {{ yourChanges.summary }}</p>
        <p v-if="yourChanges.due">{{ t('app.tasks.form.due') }}: {{ yourChanges.due }}</p>
        <p v-if="yourChanges.description">{{ t('app.tasks.form.description') }}: {{ yourChanges.description }}</p>
      </CollapsibleContent>
    </Collapsible>
    <div class="flex flex-wrap items-center gap-2">
      <Button
        v-if="writable"
        type="submit"
        :disabled="submitting"
        aria-keyshortcuts="Control+S Meta+S"
      >
        <Spinner v-if="submitting" class="size-4" />
        {{ t('app.tasks.form.save') }}
      </Button>
      <Button v-if="writable" type="button" variant="destructive" :disabled="submitting" @click="emit('delete')">
        {{ t('app.tasks.form.delete') }}
      </Button>
      <Button type="button" variant="ghost" @click="emit('history')">
        {{ t('app.tasks.form.history') }}
      </Button>
    </div>
  </form>
</template>
