<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import { Button } from '@/components/ui/button'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { parseQuickAdd } from '@/components/tasks/quickAdd'
import { normalizeTagName } from '@/lib/tags'

const props = withDefaults(
  defineProps<{
    calendars: Collection[]
    submitting: boolean
    preferredCalendarId?: number | null
  }>(),
  { preferredCalendarId: null },
)

const emit = defineEmits<{
  submit: [payload: { summary: string; tags: string[]; due: string | null; calendarId: number }]
}>()

const { t } = useI18n()
const title = ref('')
const due = ref<string | null>(null)
const extractedTags = ref<string[]>([])
const inputRef = ref<{ focus: () => void } | null>(null)
const selectedCalendarId = ref<number | null>(null)

const writableCalendars = computed(() =>
  props.calendars.filter(
    (item) =>
      !isReadonlyCollection(item) &&
      (item.supported_components.length === 0 || item.supported_components.includes('VTODO')),
  ),
)

function defaultCalendarId(): number | null {
  const writable = writableCalendars.value
  if (
    props.preferredCalendarId != null &&
    writable.some((item) => item.id === props.preferredCalendarId)
  ) {
    return props.preferredCalendarId
  }
  return writable[0]?.id ?? null
}

function syncSelectedCalendar(): void {
  if (
    selectedCalendarId.value != null &&
    writableCalendars.value.some((item) => item.id === selectedCalendarId.value)
  ) {
    return
  }
  selectedCalendarId.value = defaultCalendarId()
}

watch([writableCalendars, () => props.preferredCalendarId], syncSelectedCalendar, {
  immediate: true,
})

const canSubmit = computed(() => selectedCalendarId.value != null)

function focus(): void {
  inputRef.value?.focus()
}

function reset(): void {
  title.value = ''
  due.value = null
  extractedTags.value = []
  selectedCalendarId.value = defaultCalendarId()
}

defineExpose({ focus, reset })

function addTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || extractedTags.value.some((item) => normalizeTagName(item) === normalized))
    return
  extractedTags.value = [...extractedTags.value, name]
}

function removeTag(name: string): void {
  const normalized = normalizeTagName(name)
  extractedTags.value = extractedTags.value.filter((item) => normalizeTagName(item) !== normalized)
}

function onCalendarChange(value: unknown): void {
  const parsed = Number(String(value ?? ''))
  if (writableCalendars.value.some((item) => item.id === parsed)) selectedCalendarId.value = parsed
}

function submit(): void {
  if (readOnly.value || props.submitting || selectedCalendarId.value == null) return
  const parsed = parseQuickAdd(title.value)
  const summary = parsed.summary
  if (!summary) return
  emit('submit', {
    summary,
    tags: [
      ...new Map(
        [...parsed.tags, ...extractedTags.value].map((tag) => [normalizeTagName(tag), tag]),
      ).values(),
    ],
    due: due.value,
    calendarId: selectedCalendarId.value,
  })
}
</script>

<template>
  <form class="flex flex-col gap-3 px-4 py-3 md:flex-row md:items-end" @submit.prevent="submit">
    <div class="flex min-w-0 flex-1 flex-col gap-1">
      <SmartTextInput
        ref="inputRef"
        v-model="title"
        :selected-tags="extractedTags"
        show-selected-tags
        :placeholder="t('app.tasks.quickAddPlaceholder')"
        :aria-label="t('app.tasks.quickAdd')"
        :disabled="readOnly || !canSubmit || submitting"
        @tag="addTag"
        @remove-tag="removeTag"
      />
      <p v-if="!canSubmit" class="text-content-muted text-xs">
        {{ t('app.tasks.quickAddNeedCalendar') }}
      </p>
      <p v-else-if="writableCalendars.length === 1" class="text-content-muted text-xs">
        {{ t('form.collection.label') }} · {{ writableCalendars[0]?.name }}
      </p>
      <Select
        v-else-if="writableCalendars.length > 1"
        :model-value="selectedCalendarId != null ? String(selectedCalendarId) : undefined"
        :disabled="submitting"
        @update:model-value="onCalendarChange"
      >
        <SelectTrigger size="sm" class="w-full" :aria-label="t('form.collection.label')">
          <SelectValue :placeholder="t('form.collection.placeholder')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="item in writableCalendars" :key="item.id" :value="String(item.id)">
            {{ item.name }}
          </SelectItem>
        </SelectContent>
      </Select>
    </div>
    <div class="md:w-56">
      <NaturalDateInput v-model="due" />
    </div>
    <Button type="submit" :disabled="readOnly || !canSubmit || submitting || !title.trim()">
      <Spinner v-if="submitting" class="size-4" />
      {{ t('app.tasks.quickAdd') }}
    </Button>
  </form>
</template>
