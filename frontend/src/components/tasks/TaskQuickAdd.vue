<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { isReadonlyCollection, type Collection } from '@/api/collections'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Spinner } from '@/components/ui/spinner'
import NaturalDateInput from '@/components/form/NaturalDateInput.vue'
import { parseQuickAdd } from '@/components/tasks/quickAdd'

const props = defineProps<{
  calendars: Collection[]
  submitting: boolean
  weekStart?: number
}>()

const emit = defineEmits<{
  submit: [payload: { summary: string; tags: string[]; due: string | null; calendarId: number }]
}>()

const { t } = useI18n()
const title = ref('')
const due = ref<string | null>(null)
const inputRef = ref<{ $el?: HTMLInputElement } | null>(null)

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
  const root = inputRef.value as unknown as { $el?: HTMLElement } | HTMLElement | null
  const el = root && '$el' in (root as object) ? (root as { $el?: HTMLElement }).$el : (root as HTMLElement | null)
  const input = el instanceof HTMLElement ? el.querySelector('input') ?? el : null
  if (input instanceof HTMLInputElement) input.focus()
}

defineExpose({ focus })

function onEnter(event: KeyboardEvent): void {
  if (event.isComposing) return
  event.preventDefault()
  submit()
}

function submit(): void {
  if (props.submitting || !canSubmit.value || defaultCalendarId.value == null) return
  const parsed = parseQuickAdd(title.value)
  const summary = parsed.summary
  if (!summary) return
  emit('submit', {
    summary,
    tags: parsed.tags,
    due: due.value ?? parsed.due,
    calendarId: defaultCalendarId.value,
  })
  title.value = ''
  due.value = null
}
</script>

<template>
  <form class="flex flex-col gap-3 px-4 py-3 md:flex-row md:items-end" @submit.prevent="submit">
    <div class="flex min-w-0 flex-1 flex-col gap-1">
      <Input
        ref="inputRef"
        v-model="title"
        :placeholder="t('app.tasks.quickAddPlaceholder')"
        :aria-label="t('app.tasks.quickAdd')"
        :disabled="!canSubmit || submitting"
        @keydown.enter="onEnter"
      />
      <p v-if="!canSubmit" class="text-content-muted text-xs">{{ t('app.tasks.quickAddNeedCalendar') }}</p>
    </div>
    <div class="md:w-56">
      <NaturalDateInput v-model="due" :week-start="weekStart" />
    </div>
    <Button type="submit" :disabled="!canSubmit || submitting || !title.trim()">
      <Spinner v-if="submitting" class="size-4" />
      {{ t('app.tasks.quickAdd') }}
    </Button>
  </form>
</template>
