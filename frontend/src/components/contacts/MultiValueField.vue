<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Plus, Star, X } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

export interface TypeOption {
  value: string
  label: string
}

export interface MultiValueItem {
  id: string
  label: string
  value: string
  preferred?: boolean
}

const CUSTOM_TYPE = '__custom__'

const items = defineModel<MultiValueItem[]>({ required: true })

const props = defineProps<{
  typeOptions: TypeOption[]
  valuePlaceholder?: string
  addLabel: string
  valueType?: 'text' | 'email' | 'tel'
}>()

const { t } = useI18n()

function isKnownLabel(label: string): boolean {
  return props.typeOptions.some((item) => item.label === label)
}

function selectValue(label: string): string {
  return props.typeOptions.find((item) => item.label === label)?.value ?? CUSTOM_TYPE
}

function selectLabel(label: string): string {
  return isKnownLabel(label) ? label : t('app.contacts.typeCustom')
}

function onType(id: string, value: unknown): void {
  if (typeof value !== 'string') return
  if (value === CUSTOM_TYPE) {
    const row = items.value.find((item) => item.id === id)
    if (row && isKnownLabel(row.label)) {
      items.value = items.value.map((item) => (item.id === id ? { ...item, label: '' } : item))
    }
    return
  }
  const option = props.typeOptions.find((item) => item.value === value)
  if (option) updateLabel(id, option.label)
}

function updateLabel(id: string, label: string | number): void {
  const text = String(label)
  items.value = items.value.map((item) => (item.id === id ? { ...item, label: text } : item))
}

function updateValue(id: string, value: string | number): void {
  const text = String(value)
  items.value = items.value.map((item) => (item.id === id ? { ...item, value: text } : item))
}

function togglePreferred(id: string): void {
  const turningOff = Boolean(items.value.find((item) => item.id === id)?.preferred)
  items.value = items.value.map((item) => ({
    ...item,
    preferred: turningOff ? false : item.id === id,
  }))
}

function removeRow(id: string): void {
  items.value = items.value.filter((item) => item.id !== id)
}

function addRow(): void {
  items.value = [
    ...items.value,
    {
      id: crypto.randomUUID(),
      label: props.typeOptions[0]?.label ?? '',
      value: '',
      preferred: false,
    },
  ]
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <div v-for="row in items" :key="row.id" class="flex items-center gap-2">
      <Select :model-value="selectValue(row.label)" @update:model-value="onType(row.id, $event)">
        <SelectTrigger class="h-9 w-28 shrink-0" :aria-label="t('app.contacts.fieldType')">
          <SelectValue>{{ selectLabel(row.label) }}</SelectValue>
        </SelectTrigger>
        <SelectContent>
          <SelectItem v-for="option in typeOptions" :key="option.value" :value="option.value">
            {{ option.label }}
          </SelectItem>
          <SelectItem :value="CUSTOM_TYPE">{{ t('app.contacts.typeCustom') }}</SelectItem>
        </SelectContent>
      </Select>
      <Input
        v-if="!isKnownLabel(row.label)"
        class="h-9 w-24 shrink-0"
        :model-value="row.label"
        :aria-label="t('app.contacts.typeCustom')"
        @update:model-value="updateLabel(row.id, $event)"
      />
      <Input
        class="h-9 min-w-0 flex-1"
        :type="valueType ?? 'text'"
        :model-value="row.value"
        :placeholder="valuePlaceholder"
        :aria-label="t('app.contacts.fieldValue')"
        @update:model-value="updateValue(row.id, $event)"
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        :aria-label="t('app.contacts.preferred')"
        :aria-pressed="Boolean(row.preferred)"
        @click="togglePreferred(row.id)"
      >
        <Star class="size-4" :class="row.preferred && 'fill-current'" />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        :aria-label="t('app.contacts.removeRow')"
        @click="removeRow(row.id)"
      >
        <X class="size-4" />
      </Button>
    </div>
    <Button type="button" variant="ghost" size="sm" class="w-fit" @click="addRow">
      <Plus class="size-4" />
      {{ addLabel }}
    </Button>
  </div>
</template>
