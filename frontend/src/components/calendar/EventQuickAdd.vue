<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { Collection } from '@/api/collections'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { focusFirstInvalid } from '@/lib/focusInvalid'
import { normalizeTagName } from '@/lib/tags'
import type { EventTimePreset } from './eventTimePresets'

const title = defineModel<string>({ default: '' })
const tags = defineModel<string[]>('tags', { default: () => [] })
const calendarId = defineModel<number | null>('calendarId', { default: null })

const props = withDefaults(
  defineProps<{
    submitting?: boolean
    activeTimePreset?: EventTimePreset | null
    rangeLabel?: string
    anchorIsToday?: boolean
    nextDayLabel?: string
    calendars?: Collection[]
  }>(),
  {
    submitting: false,
    activeTimePreset: null,
    rangeLabel: '',
    anchorIsToday: true,
    nextDayLabel: '',
    calendars: () => [],
  },
)

const emit = defineEmits<{
  save: []
  more: []
  timePreset: [value: EventTimePreset]
  tag: [name: string]
}>()

const { t } = useI18n()
const inputRef = ref<{ focus: () => void } | null>(null)
const titleError = ref('')
const formRef = ref<HTMLFormElement | null>(null)

const canSave = computed(
  () =>
    Boolean(title.value.trim()) &&
    !props.submitting &&
    (props.calendars.length === 0 || calendarId.value != null),
)

const morningLabel = computed(() =>
  props.anchorIsToday ? t('app.calendar.editor.todayMorning') : t('app.calendar.editor.morning'),
)
const afternoonLabel = computed(() =>
  props.anchorIsToday
    ? t('app.calendar.editor.todayAfternoon')
    : t('app.calendar.editor.afternoon'),
)
const nextMorningLabel = computed(() =>
  props.anchorIsToday
    ? t('app.calendar.editor.tomorrowMorning')
    : t('app.calendar.editor.presetAt', { date: props.nextDayLabel, time: '09:00' }),
)
const nextAfternoonLabel = computed(() =>
  props.anchorIsToday
    ? t('app.calendar.editor.tomorrowAfternoon')
    : t('app.calendar.editor.presetAt', { date: props.nextDayLabel, time: '14:00' }),
)

function removeTag(name: string): void {
  const normalized = normalizeTagName(name)
  tags.value = tags.value.filter((item) => normalizeTagName(item) !== normalized)
}

function onCalendarChange(value: unknown): void {
  const raw = String(value ?? '')
  const parsed = Number(raw)
  calendarId.value = Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function onSave(): void {
  if (props.submitting) return
  if (!title.value.trim()) {
    titleError.value = t('app.calendar.quickAdd.placeholder')
    void nextTick(() => {
      inputRef.value?.focus()
      if (formRef.value) focusFirstInvalid(formRef.value)
    })
    return
  }
  titleError.value = ''
  emit('save')
}

watch(title, () => {
  if (titleError.value && title.value.trim()) titleError.value = ''
})

onMounted(async () => {
  await nextTick()
  inputRef.value?.focus()
})
</script>

<template>
  <form ref="formRef" class="flex flex-col gap-3" @submit.prevent="onSave">
    <p v-if="rangeLabel" class="text-content-muted text-xs" data-testid="quick-range-label">
      {{ rangeLabel }}
    </p>
    <SmartTextInput
      ref="inputRef"
      v-model="title"
      :selected-tags="tags"
      show-selected-tags
      :placeholder="t('app.calendar.quickAdd.placeholder')"
      :aria-label="t('app.calendar.quickAdd.placeholder')"
      :aria-invalid="Boolean(titleError)"
      :aria-describedby="titleError ? 'quick-add-title-error' : undefined"
      @tag="emit('tag', $event)"
      @remove-tag="removeTag"
    />
    <p v-if="titleError" id="quick-add-title-error" class="text-danger text-xs" role="alert">
      {{ titleError }}
    </p>
    <div v-if="calendars.length > 0" class="flex flex-col gap-1">
      <Select
        :model-value="calendarId != null ? String(calendarId) : undefined"
        @update:model-value="onCalendarChange"
      >
        <SelectTrigger size="sm" class="w-full" :aria-label="t('form.collection.label')">
          <SelectValue :placeholder="t('form.collection.placeholder')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="item in calendars" :key="item.id" :value="String(item.id)">
            {{ item.name }}
          </SelectItem>
        </SelectContent>
      </Select>
    </div>
    <div
      v-if="!rangeLabel"
      class="flex flex-wrap items-center gap-1"
      :aria-label="t('app.calendar.editor.commonTimes')"
    >
      <Button
        type="button"
        :variant="activeTimePreset === 'todayMorning' ? 'secondary' : 'ghost'"
        size="xs"
        data-testid="time-preset-morning"
        :aria-pressed="activeTimePreset === 'todayMorning'"
        @click="emit('timePreset', 'todayMorning')"
      >
        {{ morningLabel }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'todayAfternoon' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'todayAfternoon'"
        @click="emit('timePreset', 'todayAfternoon')"
      >
        {{ afternoonLabel }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'tomorrowMorning' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'tomorrowMorning'"
        @click="emit('timePreset', 'tomorrowMorning')"
      >
        {{ nextMorningLabel }}
      </Button>
      <Button
        type="button"
        :variant="activeTimePreset === 'tomorrowAfternoon' ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="activeTimePreset === 'tomorrowAfternoon'"
        @click="emit('timePreset', 'tomorrowAfternoon')"
      >
        {{ nextAfternoonLabel }}
      </Button>
    </div>
    <div class="flex justify-end gap-2">
      <Button type="button" variant="ghost" size="sm" @click="emit('more')">
        {{ t('app.calendar.quickAdd.more') }}
      </Button>
      <Button type="submit" size="sm" :disabled="!canSave" :aria-busy="submitting">
        <Spinner v-if="submitting" class="size-4" />
        {{ t('app.calendar.quickAdd.save') }}
      </Button>
    </div>
  </form>
</template>
