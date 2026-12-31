<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Input } from '@/components/ui/input'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { invalidRange, type DateRange } from '@/composables/useDateRange'

const range = defineModel<DateRange>({ required: true })
const { t } = useI18n()
const modes = ['week', 'all', 'custom'] as const

function select(value: unknown) {
  const mode = modes.find((item) => item === value)
  if (mode) range.value = { mode, from: '', to: '' }
}
</script>

<template>
  <fieldset class="min-w-0 space-y-2 text-sm">
    <legend>{{ t('app.filters.dateRange') }}</legend>
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      :model-value="range.mode"
      :aria-label="t('app.filters.dateRange')"
      @update:model-value="select"
    >
      <ToggleGroupItem v-for="mode in modes" :key="mode" :value="mode">
        {{ t('app.filters.range.' + mode) }}
      </ToggleGroupItem>
    </ToggleGroup>
    <div v-if="range.mode === 'custom'" class="grid grid-cols-2 gap-2">
      <label v-for="key in ['from', 'to'] as const" :key="key" class="grid min-w-0 gap-1">
        {{ t('app.filters.range.' + key) }}
        <Input
          type="date"
          min="0001-01-01"
          max="9999-12-30"
          :model-value="range[key]"
          @update:model-value="range = { ...range, [key]: String($event) }"
        />
      </label>
    </div>
    <p v-if="invalidRange(range)" role="alert" class="text-danger">
      {{ t('app.filters.range.invalid') }}
    </p>
  </fieldset>
</template>
