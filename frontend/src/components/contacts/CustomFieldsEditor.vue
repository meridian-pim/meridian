<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Plus, X } from '@lucide/vue'

import type { CustomFieldRow } from '@/components/contacts/fields'
import { emptyCustomField } from '@/components/contacts/fields'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const props = defineProps<{
  modelValue: CustomFieldRow[]
}>()

const emit = defineEmits<{
  'update:modelValue': [value: CustomFieldRow[]]
}>()

const { t } = useI18n()

function patch(index: number, partial: Partial<CustomFieldRow>): void {
  emit(
    'update:modelValue',
    props.modelValue.map((item, i) => (i === index ? { ...item, ...partial } : item)),
  )
}

function removeRow(index: number): void {
  emit(
    'update:modelValue',
    props.modelValue.filter((_, i) => i !== index),
  )
}

function addRow(): void {
  emit('update:modelValue', [...props.modelValue, emptyCustomField()])
}
</script>

<template>
  <section class="flex flex-col gap-2" data-section="custom-fields" :aria-label="t('app.contacts.customFields')">
    <h3 class="text-base font-medium">{{ t('app.contacts.customFields') }}</h3>
    <div v-for="(row, index) in modelValue" :key="`${row.key}-${index}`" class="flex items-center gap-2">
      <Input
        class="h-9 w-32 shrink-0"
        :model-value="row.name"
        :placeholder="t('app.contacts.fieldName')"
        :aria-label="t('app.contacts.fieldName')"
        @update:model-value="patch(index, { name: String($event) })"
      />
      <Input
        class="h-9 min-w-0 flex-1"
        :model-value="row.value"
        :placeholder="t('app.contacts.fieldValue')"
        :aria-label="t('app.contacts.fieldValue')"
        @update:model-value="patch(index, { value: String($event) })"
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        :aria-label="t('app.contacts.removeRow')"
        @click="removeRow(index)"
      >
        <X class="size-4" />
      </Button>
    </div>
    <Button type="button" variant="ghost" size="sm" class="w-fit" @click="addRow">
      <Plus class="size-4" />
      {{ t('app.contacts.addField') }}
    </Button>
  </section>
</template>
