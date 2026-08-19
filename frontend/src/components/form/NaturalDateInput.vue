<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { parseNaturalDate } from '@/lib/naturalDate'

const isoDate = defineModel<string | null>({ default: null })

const props = defineProps<{
  weekStart?: number
  now?: Date
}>()

const { t, locale } = useI18n()
const draft = ref(isoDate.value ?? '')
const inputId = useId()
const parsedId = `${inputId}-parsed`
const errorId = `${inputId}-error`

watch(isoDate, (value) => {
  if (value && value !== draft.value) draft.value = value
  if (!value && /^\d{4}-\d{2}-\d{2}$/.test(draft.value)) draft.value = ''
})

const parsed = computed(() => parseNaturalDate(draft.value, { now: props.now, weekStart: props.weekStart }))

const formatted = computed(() => {
  if (!parsed.value) return ''
  const [y, m, d] = parsed.value.split('-').map(Number)
  if (!y || !m || !d) return parsed.value
  return new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium' }).format(new Date(y, m - 1, d))
})

function commit(): void {
  isoDate.value = parsed.value
}

function onInput(value: string | number): void {
  draft.value = String(value)
  const next = parseNaturalDate(draft.value, { now: props.now, weekStart: props.weekStart })
  if (next) isoDate.value = next
}
</script>

<template>
  <div class="flex flex-col gap-1">
    <Label :for="inputId">{{ t('form.naturalDate.label') }}</Label>
    <Input
      :id="inputId"
      :model-value="draft"
      :placeholder="t('form.naturalDate.placeholder')"
      :aria-invalid="draft.length > 0 && !parsed"
      :aria-describedby="parsed ? parsedId : draft.trim() ? errorId : undefined"
      @update:model-value="onInput"
      @blur="commit"
    />
    <p v-if="parsed" :id="parsedId" class="text-content-muted text-xs">
      {{ t('form.naturalDate.parsedAs', { date: formatted }) }}
    </p>
    <p v-else-if="draft.trim()" :id="errorId" class="text-danger text-xs" role="alert">{{ t('form.naturalDate.invalid') }}</p>
  </div>
</template>
