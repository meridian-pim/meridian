<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Plus, X } from '@lucide/vue'

import type { ContactDateKind } from '@/api/contacts'
import { dateRowError, emptyDate, type DateRow } from '@/components/contacts/fields'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const items = defineModel<DateRow[]>({ required: true })

const props = defineProps<{
  error?: string
}>()

const { t } = useI18n()

function rowInvalid(row: DateRow): boolean {
  return Boolean(props.error) && dateRowError(row) != null
}

const kinds: ContactDateKind[] = ['birthday', 'anniversary', 'custom']

function patch(id: string, partial: Partial<DateRow>): void {
  items.value = items.value.map((item) => (item.id === id ? { ...item, ...partial } : item))
}

function parseIntOrNull(value: string | number): number | null {
  const text = String(value).trim()
  if (!text) return null
  const n = Number(text)
  return Number.isFinite(n) ? Math.trunc(n) : null
}

function removeRow(id: string): void {
  items.value = items.value.filter((item) => item.id !== id)
}

function addRow(): void {
  items.value = [...items.value, emptyDate()]
}

function kindLabel(kind: ContactDateKind): string {
  return t(`app.contacts.dateKinds.${kind}`)
}

function onKind(id: string, value: unknown): void {
  if (value === 'birthday' || value === 'anniversary' || value === 'custom') {
    patch(id, { kind: value })
  }
}

function toggleOmitYear(row: DateRow, checked: boolean | 'indeterminate'): void {
  patch(row.id, { year: checked === true ? null : row.year ?? new Date().getFullYear() })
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
        <Select :model-value="row.kind" @update:model-value="onKind(row.id, $event)">
          <SelectTrigger class="w-32" :aria-label="t('app.contacts.fieldType')">
            <SelectValue>{{ kindLabel(row.kind) }}</SelectValue>
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="kind in kinds" :key="kind" :value="kind">
              {{ kindLabel(kind) }}
            </SelectItem>
          </SelectContent>
        </Select>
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
      <div class="flex flex-wrap items-end gap-2">
        <div v-if="row.year !== null" class="flex w-20 flex-col gap-1">
          <Label class="text-content-muted text-xs">{{ t('app.contacts.year') }}</Label>
          <Input
            type="number"
            :model-value="row.year ?? ''"
            :aria-label="t('app.contacts.year')"
            :aria-invalid="rowInvalid(row) ? true : undefined"
            :aria-describedby="rowInvalid(row) ? 'contact-date-error' : undefined"
            @update:model-value="patch(row.id, { year: parseIntOrNull($event) })"
          />
        </div>
        <div class="flex w-16 flex-col gap-1">
          <Label class="text-content-muted text-xs">{{ t('app.contacts.month') }}</Label>
          <Input
            type="number"
            min="1"
            max="12"
            :model-value="row.month ?? ''"
            :aria-label="t('app.contacts.month')"
            :aria-invalid="rowInvalid(row) ? true : undefined"
            :aria-describedby="rowInvalid(row) ? 'contact-date-error' : undefined"
            @update:model-value="patch(row.id, { month: parseIntOrNull($event) })"
          />
        </div>
        <div class="flex w-16 flex-col gap-1">
          <Label class="text-content-muted text-xs">{{ t('app.contacts.day') }}</Label>
          <Input
            type="number"
            min="1"
            max="31"
            :model-value="row.day ?? ''"
            :aria-label="t('app.contacts.day')"
            :aria-invalid="rowInvalid(row) ? true : undefined"
            :aria-describedby="rowInvalid(row) ? 'contact-date-error' : undefined"
            @update:model-value="patch(row.id, { day: parseIntOrNull($event) })"
          />
        </div>
        <label class="flex items-center gap-2 text-sm">
          <Checkbox
            :model-value="row.year === null"
            @update:model-value="toggleOmitYear(row, $event)"
          />
          {{ t('app.contacts.omitYear') }}
        </label>
      </div>
      <Input
        v-if="row.kind === 'custom'"
        :model-value="row.label"
        :placeholder="t('app.contacts.dateLabel')"
        :aria-label="t('app.contacts.dateLabel')"
        @update:model-value="patch(row.id, { label: String($event) })"
      />
    </div>
    <p v-if="error" id="contact-date-error" class="text-danger text-xs" role="alert">
      {{ error }}
    </p>
    <Button type="button" variant="ghost" size="sm" class="w-fit" @click="addRow">
      <Plus class="size-4" />
      {{ t('app.contacts.addDate') }}
    </Button>
  </div>
</template>
