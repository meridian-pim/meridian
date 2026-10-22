<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { dateTimeLocalToOffsetIso, isoToDateTimeLocal } from '@/components/calendar/eventTime'
import { copyAlarms, type AlarmSpec } from '@/lib/alarms'

const alarms = defineModel<AlarmSpec[]>({ default: () => [] })
const props = defineProps<{ timezone: string; unsupportedCount?: number; disabled?: boolean }>()
const { t } = useI18n()
const open = ref(false)
const draft = ref<AlarmSpec[]>([])
const selected = ref(0)
const baseline = ref('')
const openingSnapshot = ref('')
const errors = ref<Record<number, string>>({})
const kind = ref<'relative' | 'absolute'>('relative')
const related = ref<'START' | 'END'>('START')
const offset = ref(-15)
const atLocal = ref('')
const current = computed(() => draft.value[selected.value])
const dirty = computed(() => JSON.stringify(alarms.value) !== baseline.value)
const summary = computed(() => {
  if (alarms.value.length === 0) return t('form.reminder.none')
  if (alarms.value.length === 1 && alarms.value[0]) return formatAlarm(alarms.value[0])
  return t('form.reminder.count', { n: alarms.value.length })
})

function formatAlarm(alarm: AlarmSpec): string {
  if (alarm.trigger_type === 'absolute' && alarm.at) {
    return new Intl.DateTimeFormat(undefined, { timeZone: props.timezone, dateStyle: 'medium', timeStyle: 'short' }).format(new Date(alarm.at))
  }
  const n = alarm.offset_minutes ?? 0
  const anchor = alarm.related === 'END' ? t('form.reminder.end') : t('form.reminder.start')
  if (n === 0) return t('form.reminder.atAnchor', { anchor })
  return t(n < 0 ? 'form.reminder.beforeAnchor' : 'form.reminder.afterAnchor', { n: Math.abs(n), anchor })
}

function loadEditor(alarm: AlarmSpec): void {
  kind.value = alarm.trigger_type
  related.value = alarm.related ?? 'START'
  offset.value = alarm.offset_minutes ?? -15
  atLocal.value = alarm.at ? isoToDateTimeLocal(alarm.at, props.timezone) : ''
}

function flushEditor(): void {
  const alarm = current.value
  if (!alarm) return
  if (kind.value === 'relative') {
    alarm.trigger_type = 'relative'
    alarm.offset_minutes = Number(offset.value)
    alarm.related = related.value
    delete alarm.at
  } else {
    alarm.trigger_type = 'absolute'
    alarm.at = atLocal.value ? dateTimeLocalToOffsetIso(atLocal.value, props.timezone) : null
    delete alarm.offset_minutes
    alarm.related = 'START'
  }
}

function start(): void {
  draft.value = copyAlarms(alarms.value)
  errors.value = {}
  selected.value = 0
  openingSnapshot.value = JSON.stringify(alarms.value)
  open.value = true
  const first = draft.value[0]
  if (first) loadEditor(first)
}

function select(index: number): void {
  flushEditor()
  selected.value = index
  const alarm = draft.value[index]
  if (alarm) loadEditor(alarm)
}

function add(): void {
  flushEditor()
  draft.value.push({ trigger_type: 'relative', offset_minutes: -15, related: 'START' })
  errors.value = {}
  selected.value = draft.value.length - 1
  const alarm = draft.value[selected.value]
  if (alarm) loadEditor(alarm)
}

function remove(): void {
  if (!current.value || !window.confirm(t('form.reminder.confirmDelete'))) return
  draft.value.splice(selected.value, 1)
  errors.value = {}
  if (draft.value.length) {
    selected.value = Math.min(selected.value, draft.value.length - 1)
    const alarm = draft.value[selected.value]
    if (alarm) loadEditor(alarm)
  } else {
    selected.value = 0
    kind.value = 'relative'
    related.value = 'START'
    offset.value = -15
    atLocal.value = ''
  }
}

function applyPreset(minutes: number): void {
  kind.value = 'relative'
  related.value = 'START'
  offset.value = minutes
  flushEditor()
}

function save(): void {
  flushEditor()
  errors.value = {}
  for (let i = 0; i < draft.value.length; i += 1) {
    const alarm = draft.value[i]
    if (!alarm) continue
    if (alarm.trigger_type === 'relative' && !Number.isSafeInteger(alarm.offset_minutes)) {
      errors.value[i] = t('form.reminder.invalidOffset')
    } else if (alarm.trigger_type === 'absolute' && (!alarm.at || !Number.isFinite(Date.parse(alarm.at)))) {
      errors.value[i] = t('form.reminder.invalidAbsolute')
    }
  }
  if (Object.keys(errors.value).length) {
    selected.value = Number(Object.keys(errors.value)[0])
    const alarm = draft.value[selected.value]
    if (alarm) loadEditor(alarm)
    return
  }
  alarms.value = copyAlarms(draft.value)
  open.value = false
}

function requestOpen(next: boolean): void {
  if (next) {
    start()
    return
  }
  flushEditor()
  if (JSON.stringify(draft.value) !== openingSnapshot.value && !window.confirm(t('form.reminder.confirmDiscard'))) return
  open.value = false
}

function isDirty(): boolean {
  return dirty.value
}

function markPristine(): void {
  baseline.value = JSON.stringify(alarms.value)
}

watch(kind, (next) => {
  if (next === 'absolute' && !atLocal.value) atLocal.value = isoToDateTimeLocal(new Date().toISOString(), props.timezone)
})

defineExpose({ dirty, isDirty, markPristine })
</script>

<template>
  <div class="flex flex-col gap-2">
    <Label>{{ t('form.reminder.label') }}</Label>
    <Button type="button" variant="outline" class="justify-start" :disabled="disabled" @click="start">
      {{ summary }}
      <span v-if="unsupportedCount" class="ml-2 text-content-muted">{{ t('form.reminder.complexPreserved', { n: unsupportedCount }) }}</span>
    </Button>
    <Dialog :open="open" @update:open="requestOpen">
      <DialogContent class="max-w-3xl">
        <DialogHeader>
          <DialogTitle>{{ t('form.reminder.manage') }}</DialogTitle>
          <DialogDescription>{{ t('form.reminder.manageHint') }}</DialogDescription>
        </DialogHeader>
        <div class="grid min-h-72 gap-4 md:grid-cols-[minmax(12rem,0.8fr)_minmax(0,1.2fr)]">
          <section class="flex flex-col gap-2">
            <Button type="button" variant="outline" @click="add">{{ t('form.reminder.add') }}</Button>
            <Button
              v-for="(alarm, index) in draft"
              :key="index"
              type="button"
              :variant="index === selected ? 'secondary' : 'ghost'"
              class="justify-start"
              @click="select(index)"
            >
              <span class="truncate">{{ formatAlarm(alarm) }}</span>
              <span v-if="errors[index]" class="ml-auto text-destructive">!</span>
            </Button>
          </section>
          <section v-if="current" class="flex flex-col gap-3">
            <div class="flex flex-wrap gap-2">
              <Button v-for="preset in [-1440, -60, -15, 0, 15]" :key="preset" type="button" variant="outline" size="sm" @click="applyPreset(preset)">
                {{ preset === 0 ? t('form.reminder.onTime') : t(preset < 0 ? 'form.reminder.minutesBefore' : 'form.reminder.minutesAfter', { n: Math.abs(preset) }) }}
              </Button>
            </div>
            <div class="flex flex-wrap gap-3">
              <label class="flex items-center gap-2"><input v-model="kind" type="radio" value="relative" />{{ t('form.reminder.relative') }}</label>
              <label class="flex items-center gap-2"><input v-model="kind" type="radio" value="absolute" />{{ t('form.reminder.absolute') }}</label>
            </div>
            <template v-if="kind === 'relative'">
              <Label>{{ t('form.reminder.anchor') }}</Label>
              <select v-model="related" class="h-9 rounded-md border bg-background px-3">
                <option value="START">{{ t('form.reminder.start') }}</option>
                <option value="END">{{ t('form.reminder.end') }}</option>
              </select>
              <Label>{{ t('form.reminder.offsetSigned') }}</Label>
              <Input v-model.number="offset" type="number" step="1" />
            </template>
            <template v-else>
              <Label>{{ t('form.reminder.absoluteAt') }} ({{ timezone }})</Label>
              <Input v-model="atLocal" type="datetime-local" />
            </template>
            <p v-if="errors[selected]" class="text-sm text-destructive">{{ errors[selected] }}</p>
            <Button v-if="draft.length" type="button" variant="destructive" class="self-start" @click="remove">{{ t('form.reminder.delete') }}</Button>
          </section>
          <p v-else class="text-sm text-content-muted">{{ t('form.reminder.empty') }}</p>
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="requestOpen(false)">{{ t('common.action.cancel') }}</Button>
          <Button type="button" @click="save">{{ t('common.action.save') }}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
