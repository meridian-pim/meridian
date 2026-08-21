<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Plus, X } from '@lucide/vue'

import type { AddressRow } from '@/components/contacts/fields'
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

const CUSTOM_TYPE = '__custom__'

const items = defineModel<AddressRow[]>({ required: true })

const props = defineProps<{
  typeOptions: TypeOption[]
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
    if (row && isKnownLabel(row.label)) patch(id, { label: '' })
    return
  }
  const option = props.typeOptions.find((item) => item.value === value)
  if (option) patch(id, { label: option.label })
}

function patch(id: string, partial: Partial<AddressRow>): void {
  items.value = items.value.map((item) => (item.id === id ? { ...item, ...partial } : item))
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
      street: '',
      locality: '',
      region: '',
      postal_code: '',
      country: '',
    },
  ]
}
</script>

<template>
  <div class="flex flex-col gap-3">
    <div
      v-for="row in items"
      :key="row.id"
      class="border-border-subtle flex flex-col gap-2 rounded-md border p-3"
    >
      <div class="flex items-center gap-2">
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
          @update:model-value="patch(row.id, { label: String($event) })"
        />
        <Button
          type="button"
          variant="ghost"
          size="icon-xs"
          class="ml-auto"
          :aria-label="t('app.contacts.removeRow')"
          @click="removeRow(row.id)"
        >
          <X class="size-4" />
        </Button>
      </div>
      <Input
        :model-value="row.street"
        :placeholder="t('app.contacts.street')"
        :aria-label="t('app.contacts.street')"
        @update:model-value="patch(row.id, { street: String($event) })"
      />
      <div class="grid grid-cols-2 gap-2">
        <Input
          :model-value="row.locality"
          :placeholder="t('app.contacts.locality')"
          :aria-label="t('app.contacts.locality')"
          @update:model-value="patch(row.id, { locality: String($event) })"
        />
        <Input
          :model-value="row.region"
          :placeholder="t('app.contacts.region')"
          :aria-label="t('app.contacts.region')"
          @update:model-value="patch(row.id, { region: String($event) })"
        />
        <Input
          :model-value="row.postal_code"
          :placeholder="t('app.contacts.postalCode')"
          :aria-label="t('app.contacts.postalCode')"
          @update:model-value="patch(row.id, { postal_code: String($event) })"
        />
        <Input
          :model-value="row.country"
          :placeholder="t('app.contacts.country')"
          :aria-label="t('app.contacts.country')"
          @update:model-value="patch(row.id, { country: String($event) })"
        />
      </div>
    </div>
    <Button type="button" variant="ghost" size="sm" class="w-fit" @click="addRow">
      <Plus class="size-4" />
      {{ t('app.contacts.addAddress') }}
    </Button>
  </div>
</template>
