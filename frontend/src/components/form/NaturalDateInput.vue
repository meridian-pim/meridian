<script setup lang="ts">
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarDays, X } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

const isoDate = defineModel<string | null>({ default: null })

const props = defineProps<{
  now?: Date
}>()

const { t } = useI18n()
const inputId = useId()

function formatLocalDate(value: Date): string {
  return [
    value.getFullYear(),
    String(value.getMonth() + 1).padStart(2, '0'),
    String(value.getDate()).padStart(2, '0'),
  ].join('-')
}

function dateAfter(days: number): string {
  const value = props.now ? new Date(props.now) : new Date()
  value.setHours(12, 0, 0, 0)
  value.setDate(value.getDate() + days)
  return formatLocalDate(value)
}

const presets = computed(() => [
  { label: t('form.naturalDate.today'), value: dateAfter(0) },
  { label: t('form.naturalDate.tomorrow'), value: dateAfter(1) },
  { label: t('form.naturalDate.dayAfterTomorrow'), value: dateAfter(2) },
  { label: t('form.naturalDate.nextWeek'), value: dateAfter(7) },
])

function onInput(value: string | number): void {
  isoDate.value = String(value) || null
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <Label :for="inputId">{{ t('form.naturalDate.label') }}</Label>
    <div class="relative">
      <CalendarDays class="text-content-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
      <Input
        :id="inputId"
        type="date"
        class="pr-10 pl-9"
        :model-value="isoDate ?? ''"
        @update:model-value="onInput"
      />
      <Button
        v-if="isoDate"
        type="button"
        variant="ghost"
        size="icon-xs"
        class="absolute top-1/2 right-7 -translate-y-1/2"
        :aria-label="t('form.naturalDate.clear')"
        @click="isoDate = null"
      >
        <X class="size-3" />
      </Button>
    </div>
    <div class="flex flex-wrap items-center gap-1" :aria-label="t('form.naturalDate.presets')">
      <Button
        v-for="preset in presets"
        :key="preset.value"
        type="button"
        :variant="isoDate === preset.value ? 'secondary' : 'ghost'"
        size="xs"
        :aria-pressed="isoDate === preset.value"
        @click="isoDate = preset.value"
      >
        {{ preset.label }}
      </Button>
    </div>
  </div>
</template>
