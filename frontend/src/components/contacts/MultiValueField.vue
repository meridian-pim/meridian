<script setup lang="ts">
import { computed, useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Plus, X } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

export interface TypeOption {
  value: string
  label: string
}

export interface MultiValueItem {
  id: string
  label: string
  value: string
}

const items = defineModel<MultiValueItem[]>({ required: true })

const props = defineProps<{
  typeOptions: TypeOption[]
  valuePlaceholder?: string
  addLabel: string
  valueType?: 'text' | 'email' | 'tel'
}>()

const { t } = useI18n()
const listId = useId()

const datalistOptions = computed(() => {
  const labels = props.typeOptions.map((item) => item.label)
  const extras = items.value
    .map((item) => item.label.trim())
    .filter((label) => label && !labels.includes(label))
  return [...labels, ...extras]
})

function updateLabel(id: string, label: string | number): void {
  const text = String(label)
  items.value = items.value.map((item) => (item.id === id ? { ...item, label: text } : item))
}

function updateValue(id: string, value: string | number): void {
  const text = String(value)
  items.value = items.value.map((item) => (item.id === id ? { ...item, value: text } : item))
}

function removeRow(id: string): void {
  items.value = items.value.filter((item) => item.id !== id)
}

function addRow(): void {
  items.value = [
    ...items.value,
    { id: crypto.randomUUID(), label: props.typeOptions[0]?.label ?? '', value: '' },
  ]
}
</script>

<template>
  <div class="flex flex-col gap-2">
    <datalist :id="listId">
      <option v-for="option in datalistOptions" :key="option" :value="option" />
    </datalist>
    <div v-for="row in items" :key="row.id" class="flex items-center gap-2">
      <Input
        class="h-9 w-24 shrink-0"
        :list="listId"
        :model-value="row.label"
        :aria-label="t('app.contacts.fieldType')"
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
