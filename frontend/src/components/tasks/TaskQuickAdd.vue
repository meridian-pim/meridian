<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import SmartTextInput from '@/components/form/SmartTextInput.vue'
import { parseQuickAdd } from '@/components/tasks/quickAdd'
import { normalizeTagName } from '@/lib/tags'

const props = defineProps<{
  calendars: Collection[]
  submitting: boolean
}>()

const emit = defineEmits<{
  submit: [payload: { summary: string; tags: string[]; due: string | null; calendarId: number }]
}>()

const { t } = useI18n()
const title = ref('')
const due = ref<string | null>(null)
const extractedTags = ref<string[]>([])
const inputRef = ref<{ focus: () => void } | null>(null)

const writableCalendars = computed(() =>
  props.calendars.filter(
    (item) =>
      !isReadonlyCollection(item) &&
      (item.supported_components.length === 0 || item.supported_components.includes('VTODO')),
  ),
)

const defaultCalendarId = computed(() => writableCalendars.value[0]?.id ?? null)
const canSubmit = computed(() => defaultCalendarId.value != null)

function focus(): void {
  inputRef.value?.focus()
}

defineExpose({ focus })

function addTag(name: string): void {
  const normalized = normalizeTagName(name)
  if (!normalized || extractedTags.value.some((item) => normalizeTagName(item) === normalized)) return
  extractedTags.value = [...extractedTags.value, name]
}

function removeTag(name: string): void {
  const normalized = normalizeTagName(name)
  extractedTags.value = extractedTags.value.filter((item) => normalizeTagName(item) !== normalized)
}

function submit(): void {
  if (props.submitting || !canSubmit.value || defaultCalendarId.value == null) return
  const parsed = parseQuickAdd(title.value)
  const summary = parsed.summary
  if (!summary) return
  emit('submit', {
    summary,
    tags: [...new Map([...parsed.tags, ...extractedTags.value].map((tag) => [normalizeTagName(tag), tag])).values()],
    due: due.value,
    calendarId: defaultCalendarId.value,
  })
  title.value = ''
  due.value = null
  extractedTags.value = []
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
        :disabled="!canSubmit || submitting"
        @tag="addTag"
        @remove-tag="removeTag"
      />
      <p v-if="!canSubmit" class="text-content-muted text-xs">{{ t('app.tasks.quickAddNeedCalendar') }}</p>
    </div>
    <div class="md:w-56">
      <NaturalDateInput v-model="due" />
    </div>
    <Button type="submit" :disabled="!canSubmit || submitting || !title.trim()">
      <Spinner v-if="submitting" class="size-4" />
      {{ t('app.tasks.quickAdd') }}
    </Button>
  </form>
</template>
