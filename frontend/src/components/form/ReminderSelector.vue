<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { AcceptableValue } from 'reka-ui'
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  isReminderPreset,
  type AlarmComplexity,
} from '@/lib/reminder'

const minutes = defineModel<number | null>({ default: null })

const props = defineProps<{
  alarmComplexity: AlarmComplexity
}>()

const { t } = useI18n()

const baseline = ref<number | null>(minutes.value)
const dirty = ref(false)
const customOpen = ref(!isReminderPreset(minutes.value))

const disabled = computed(() => props.alarmComplexity === 'complex')
const showClear = computed(() => !disabled.value && minutes.value !== null)

const selectValue = computed(() => {
  if (minutes.value === null) return 'none'
  if (isReminderPreset(minutes.value) && minutes.value !== null) return String(minutes.value)
  return 'custom'
})

const selectedLabel = computed(() => {
  if (minutes.value === null) return t('form.reminder.none')
  if (minutes.value === 0) return t('form.reminder.onTime')
  if (minutes.value === 60) return t('form.reminder.hourBefore')
  if (minutes.value === 1440) return t('form.reminder.dayBefore')
  if (isReminderPreset(minutes.value)) return t('form.reminder.minutesBefore', { n: minutes.value })
  return t('form.reminder.custom')
})

function setMinutes(next: number | null): void {
  if (disabled.value) return
  minutes.value = next
  dirty.value = next !== baseline.value
}

function onSelect(value: AcceptableValue): void {
  if (typeof value !== 'string') return
  const key = value
  if (key === 'none') {
    customOpen.value = false
    setMinutes(null)
    return
  }
  if (key === 'custom') {
    customOpen.value = true
    if (minutes.value === null || isReminderPreset(minutes.value)) setMinutes(15)
    return
  }
  customOpen.value = false
  setMinutes(Number(key))
}

function onCustom(value: string | number): void {
  const n = Number(value)
  if (!Number.isFinite(n) || n < 0) return
  setMinutes(Math.round(n))
}

function clear(): void {
  customOpen.value = false
  setMinutes(null)
}

function markPristine(): void {
  baseline.value = minutes.value
  dirty.value = false
}

watch(
  () => props.alarmComplexity,
  (complexity) => {
    if (complexity === 'complex') dirty.value = false
  },
)

defineExpose({
  dirty,
  markPristine,
})
</script>

<template>
  <div class="flex flex-col gap-2">
    <Label>{{ t('form.reminder.label') }}</Label>
    <div class="flex items-center gap-2">
      <Select :model-value="selectValue" :disabled="disabled" @update:model-value="onSelect">
        <SelectTrigger class="w-full" :aria-label="t('form.reminder.label')">
          <SelectValue :placeholder="selectedLabel">{{ selectedLabel }}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="none">{{ t('form.reminder.none') }}</SelectItem>
          <SelectItem value="0">{{ t('form.reminder.onTime') }}</SelectItem>
          <SelectItem value="5">{{ t('form.reminder.minutesBefore', { n: 5 }) }}</SelectItem>
          <SelectItem value="10">{{ t('form.reminder.minutesBefore', { n: 10 }) }}</SelectItem>
          <SelectItem value="15">{{ t('form.reminder.minutesBefore', { n: 15 }) }}</SelectItem>
          <SelectItem value="30">{{ t('form.reminder.minutesBefore', { n: 30 }) }}</SelectItem>
          <SelectItem value="60">{{ t('form.reminder.hourBefore') }}</SelectItem>
          <SelectItem value="1440">{{ t('form.reminder.dayBefore') }}</SelectItem>
          <SelectItem value="custom">{{ t('form.reminder.custom') }}</SelectItem>
        </SelectContent>
      </Select>
      <Button
        v-if="showClear"
        type="button"
        variant="ghost"
        size="sm"
        :aria-label="t('form.reminder.clear')"
        @click="clear"
      >
        {{ t('form.reminder.clear') }}
      </Button>
    </div>
    <Input
      v-if="customOpen && !disabled"
      type="number"
      min="0"
      :model-value="minutes ?? 0"
      :aria-label="t('form.reminder.customMinutes')"
      @update:model-value="onCustom"
    />
    <p v-if="disabled" class="text-content-muted text-xs">{{ t('form.reminder.complexHint') }}</p>
  </div>
</template>
