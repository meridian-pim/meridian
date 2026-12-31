<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Label } from '@/components/ui/label'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import type { RecurrenceScope } from '@/api/events'
import { RECURRENCE_SCOPES, recurrenceScopeState, resolveRecurrenceScope } from './recurrenceScope'

const { t } = useI18n()

function onOpenChange(open: boolean): void {
  if (open) {
    recurrenceScopeState.open = true
    return
  }
  recurrenceScopeState.open = false
  // AlertDialogAction 会先关层再跑 @click；把取消推迟到 confirm 之后。
  queueMicrotask(() => {
    if (recurrenceScopeState.resolve) resolveRecurrenceScope(null)
  })
}

function confirm(): void {
  resolveRecurrenceScope(recurrenceScopeState.selected)
}

function onSelect(value: RecurrenceScope): void {
  if (recurrenceScopeState.projectSeriesOnly && value !== 'all') return
  if (value === 'this' && recurrenceScopeState.thisDisabled) return
  recurrenceScopeState.selected = value
}
</script>

<template>
  <AlertDialog :open="recurrenceScopeState.open" @update:open="onOpenChange">
    <AlertDialogContent data-testid="recurrence-scope-dialog">
      <AlertDialogHeader>
        <AlertDialogTitle>{{ t('app.calendar.scope.title') }}</AlertDialogTitle>
        <AlertDialogDescription>
          {{ t('app.calendar.scope.description') }}
          <span v-if="recurrenceScopeState.projectSeriesOnly" class="mt-2 block">{{
            t('app.tasks.org.confirmSeries')
          }}</span>
          <span v-else-if="recurrenceScopeState.thisDisabled" class="mt-2 block">
            {{ t('app.calendar.scope.reminderSeriesOnly') }}
          </span>
        </AlertDialogDescription>
      </AlertDialogHeader>
      <RadioGroup
        :model-value="recurrenceScopeState.selected"
        class="gap-2"
        @update:model-value="onSelect($event as RecurrenceScope)"
      >
        <label
          v-for="scope in recurrenceScopeState.projectSeriesOnly ? ['all'] : RECURRENCE_SCOPES"
          :key="scope"
          class="flex items-center gap-2 text-sm"
          :class="scope === 'this' && recurrenceScopeState.thisDisabled ? 'opacity-50' : undefined"
        >
          <RadioGroupItem
            :value="scope"
            :id="`recurrence-scope-${scope}`"
            :disabled="scope === 'this' && recurrenceScopeState.thisDisabled"
          />
          <Label :for="`recurrence-scope-${scope}`">
            {{
              scope === 'this'
                ? t('app.calendar.scope.this')
                : scope === 'this_and_future'
                  ? t('app.calendar.scope.thisAndFuture')
                  : t('app.calendar.scope.all')
            }}
          </Label>
        </label>
      </RadioGroup>
      <AlertDialogFooter class="flex-row sm:justify-end">
        <AlertDialogCancel @click="resolveRecurrenceScope(null)">
          {{ t('common.action.cancel') }}
        </AlertDialogCancel>
        <AlertDialogAction data-testid="recurrence-scope-confirm" @click="confirm">
          {{ t('app.calendar.scope.confirm') }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
