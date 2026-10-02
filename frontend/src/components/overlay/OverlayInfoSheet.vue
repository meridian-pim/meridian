<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import {
  Sheet,
  SheetContent,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'

import { parseIcsProp } from './parseIcsProp'

export type OverlayKind = 'none' | 'patch' | 'hide' | 'add'

export interface OverlayFields {
  summary?: string | null
  location?: string | null
  status?: string | null
  description?: string | null
}

const open = defineModel<boolean>('open', { default: false })

const props = withDefaults(
  defineProps<{
    overlay: OverlayKind
    overlayHidden?: boolean
    i18nPrefix: 'app.calendar' | 'app.tasks'
    current: OverlayFields
    rawData?: string | null
    pending?: boolean
  }>(),
  {
    overlayHidden: false,
    rawData: null,
    pending: false,
  },
)

const emit = defineEmits<{ clearOverlay: [] }>()

const { t } = useI18n()

const kindLabel = computed(() => {
  if (props.overlayHidden || props.overlay === 'hide') {
    return t(`${props.i18nPrefix}.overlayBadgeHidden`)
  }
  if (props.overlay === 'add') return t(`${props.i18nPrefix}.overlayBadgeAdd`)
  if (props.overlay === 'patch') return t(`${props.i18nPrefix}.overlayBadge`)
  return ''
})

const isAdd = computed(() => props.overlay === 'add')

const original = computed((): OverlayFields | null => {
  if (isAdd.value || !props.rawData) return null
  return {
    summary: parseIcsProp(props.rawData, 'SUMMARY'),
    location: parseIcsProp(props.rawData, 'LOCATION'),
    description: parseIcsProp(props.rawData, 'DESCRIPTION'),
    status: parseIcsProp(props.rawData, 'STATUS'),
  }
})

function fieldRows(fields: OverlayFields): { key: string; label: string; value: string }[] {
  const rows: { key: string; label: string; value: string }[] = []
  const push = (key: keyof OverlayFields, labelKey: string) => {
    const value = fields[key]
    if (value == null || value === '') return
    rows.push({ key, label: t(`${props.i18nPrefix}.overlayInfo.${labelKey}`), value })
  }
  push('summary', 'summary')
  push('location', 'location')
  push('status', 'status')
  push('description', 'description')
  return rows
}

const currentRows = computed(() => fieldRows(props.current))
const originalRows = computed(() => (original.value ? fieldRows(original.value) : []))

function onClear(): void {
  emit('clearOverlay')
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent class="z-overlay flex flex-col gap-4" data-testid="overlay-info-sheet">
      <SheetHeader>
        <SheetTitle>{{ t(`${i18nPrefix}.overlayInfo.title`) }}</SheetTitle>
      </SheetHeader>
      <dl class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-sm">
        <dt class="text-content-muted">{{ t(`${i18nPrefix}.overlayInfo.kind`) }}</dt>
        <dd class="text-content">{{ kindLabel }}</dd>
      </dl>
      <section class="flex flex-col gap-2">
        <h3 class="text-content text-sm font-medium">
          {{ t(`${i18nPrefix}.overlayInfo.current`) }}
        </h3>
        <dl
          v-if="currentRows.length"
          class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-sm"
        >
          <template v-for="row in currentRows" :key="`cur-${row.key}`">
            <dt class="text-content-muted">{{ row.label }}</dt>
            <dd class="text-content whitespace-pre-wrap break-words">{{ row.value }}</dd>
          </template>
        </dl>
        <p v-else class="text-content-muted text-sm">—</p>
      </section>
      <section class="flex flex-col gap-2">
        <h3 class="text-content text-sm font-medium">
          {{ t(`${i18nPrefix}.overlayInfo.original`) }}
        </h3>
        <p v-if="isAdd" class="text-content-muted text-sm">
          {{ t(`${i18nPrefix}.overlayInfo.noOriginal`) }}
        </p>
        <dl
          v-else-if="originalRows.length"
          class="grid grid-cols-[auto_1fr] gap-x-3 gap-y-2 text-sm"
        >
          <template v-for="row in originalRows" :key="`orig-${row.key}`">
            <dt class="text-content-muted">{{ row.label }}</dt>
            <dd class="text-content-muted whitespace-pre-wrap break-words">{{ row.value }}</dd>
          </template>
        </dl>
        <p v-else class="text-content-muted text-sm">—</p>
      </section>
      <SheetFooter>
        <Button
          type="button"
          variant="outline"
          data-testid="clear-overlay"
          :disabled="pending"
          @click="onClear"
        >
          {{ t(`${i18nPrefix}.clearOverlay`) }}
        </Button>
      </SheetFooter>
    </SheetContent>
  </Sheet>
</template>
