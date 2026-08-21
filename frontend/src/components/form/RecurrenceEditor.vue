<script setup lang="ts">
import { computed, useId } from 'vue'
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
import { todayInZone } from '@/lib/datetime'
import {
  WEEKDAYS,
  formatRRule,
  parseRRule,
  recurrenceEndOf,
  type RecurrenceEnd,
  type RecurrenceFreq,
  type RecurrenceValue,
  type Weekday,
} from '@/lib/rrule'
import { useAuthStore } from '@/stores/auth'

const rrule = defineModel<string | null>({ default: null })

const { t } = useI18n()
const auth = useAuthStore()
const freqId = useId()

const state = computed({
  get: () => parseRRule(rrule.value),
  set: (next: RecurrenceValue) => {
    rrule.value = formatRRule(next)
  },
})

const freq = computed(() => state.value.freq)
const end = computed(() => recurrenceEndOf(state.value))

function patch(partial: Partial<RecurrenceValue>): void {
  state.value = { ...state.value, ...partial }
}

function onFreq(value: AcceptableValue): void {
  if (typeof value !== 'string') return
  const next = value as RecurrenceFreq
  if (next === 'custom') {
    patch({ freq: 'custom', raw: rrule.value ?? 'FREQ=WEEKLY' })
    return
  }
  if (next === 'none') {
    rrule.value = null
    return
  }
  patch({
    freq: next,
    raw: null,
    byDay: next === 'weekly' ? state.value.byDay : [],
    byMonthDay: next === 'monthly' ? state.value.byMonthDay : null,
  })
}

function toggleDay(day: Weekday): void {
  const current = state.value.byDay
  const next = current.includes(day) ? current.filter((item) => item !== day) : [...current, day]
  patch({ byDay: next })
}

function onEnd(next: RecurrenceEnd): void {
  if (next === 'never') patch({ until: null, count: null })
  if (next === 'until') patch({ count: null, until: state.value.until ?? untilFromToday() })
  if (next === 'count') patch({ until: null, count: state.value.count ?? 10 })
}

function untilFromToday(): string {
  return todayInZone(auth.user?.default_tzid ?? 'UTC').replaceAll('-', '')
}

function untilInput(until: string | null): string {
  if (!until) return ''
  const digits = until.replaceAll('-', '').slice(0, 8)
  if (digits.length !== 8) return ''
  return `${digits.slice(0, 4)}-${digits.slice(4, 6)}-${digits.slice(6, 8)}`
}

function onUntilInput(value: string | number): void {
  const text = String(value)
  if (!text) {
    patch({ until: null })
    return
  }
  patch({ until: text.replaceAll('-', '') })
}
</script>

<template>
  <div class="flex flex-col gap-3">
    <div class="flex flex-col gap-1">
      <Label :for="freqId">{{ t('form.recurrence.label') }}</Label>
      <Select :model-value="freq" @update:model-value="onFreq">
        <SelectTrigger :id="freqId" class="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="none">{{ t('form.recurrence.none') }}</SelectItem>
          <SelectItem value="daily">{{ t('form.recurrence.daily') }}</SelectItem>
          <SelectItem value="weekly">{{ t('form.recurrence.weekly') }}</SelectItem>
          <SelectItem value="monthly">{{ t('form.recurrence.monthly') }}</SelectItem>
          <SelectItem value="yearly">{{ t('form.recurrence.yearly') }}</SelectItem>
          <SelectItem value="custom">{{ t('form.recurrence.custom') }}</SelectItem>
        </SelectContent>
      </Select>
    </div>

    <label
      v-if="freq !== 'none' && freq !== 'custom'"
      class="flex items-center gap-2 text-sm"
    >
      {{ t('form.recurrence.interval') }}
      <Input
        type="number"
        min="1"
        :model-value="state.interval"
        @update:model-value="patch({ interval: Number(String($event)) || 1 })"
      />
    </label>

    <div v-if="freq === 'weekly'" class="flex flex-wrap gap-1">
      <Button
        v-for="day in WEEKDAYS"
        :key="day"
        type="button"
        size="sm"
        :variant="state.byDay.includes(day) ? 'default' : 'outline'"
        :aria-pressed="state.byDay.includes(day)"
        :aria-label="t(`form.recurrence.weekdays.${day}`)"
        @click="toggleDay(day)"
      >
        {{ t(`form.recurrence.weekdays.${day}`) }}
      </Button>
    </div>
    <p v-if="freq === 'weekly' && state.byDay.length === 0" class="text-content-muted text-xs">
      {{ t('form.recurrence.impliedWeekStart') }}
    </p>

    <div v-if="freq === 'monthly'" class="flex flex-col gap-1">
      <Label>{{ t('form.recurrence.byMonthDay') }}</Label>
      <Input
        type="number"
        :model-value="state.byMonthDay ?? ''"
        min="1"
        max="31"
        @update:model-value="patch({ byMonthDay: Number(String($event)) || null })"
      />
    </div>

    <div v-if="freq !== 'none' && freq !== 'custom'" class="flex flex-col gap-2">
      <label class="flex items-center gap-2 text-sm">
        <input type="radio" name="recurrence-end" :checked="end === 'never'" @change="onEnd('never')" />
        {{ t('form.recurrence.endNever') }}
      </label>
      <label class="flex items-center gap-2 text-sm">
        <input type="radio" name="recurrence-end" :checked="end === 'until'" @change="onEnd('until')" />
        {{ t('form.recurrence.endUntil') }}
      </label>
      <Input
        v-if="end === 'until'"
        type="date"
        :model-value="untilInput(state.until)"
        @update:model-value="onUntilInput"
      />
      <label class="flex items-center gap-2 text-sm">
        <input type="radio" name="recurrence-end" :checked="end === 'count'" @change="onEnd('count')" />
        {{ t('form.recurrence.endCount') }}
      </label>
      <Input
        v-if="end === 'count'"
        type="number"
        min="1"
        :model-value="state.count ?? 10"
        @update:model-value="patch({ count: Number(String($event)) || 1 })"
      />
    </div>

    <div v-if="freq === 'custom'" class="flex flex-col gap-1">
      <Label>{{ t('form.recurrence.customRule') }}</Label>
      <Input :model-value="state.raw ?? ''" readonly disabled />
      <p class="text-content-muted text-xs">{{ t('form.recurrence.otherClient') }}</p>
    </div>
  </div>
</template>
