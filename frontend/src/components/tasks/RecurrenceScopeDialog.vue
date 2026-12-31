<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import type { RecurrenceScope } from '@/api/tasks'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { recurrenceScopeState, resolveRecurrenceScope } from '@/components/tasks/useRecurrenceScope'

const { t } = useI18n()
const selected = ref<RecurrenceScope>('this')

watch(
  () => recurrenceScopeState.open,
  (open) => {
    if (!open) return
    selected.value = recurrenceScopeState.hasRecurrenceId ? 'this' : 'all'
  },
)

function onOpenChange(open: boolean): void {
  if (!open && recurrenceScopeState.resolve) resolveRecurrenceScope(null)
  recurrenceScopeState.open = open
}

function confirm(): void {
  resolveRecurrenceScope(selected.value)
}
</script>

<template>
  <AlertDialog :open="recurrenceScopeState.open" @update:open="onOpenChange">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ t('app.tasks.scope.title') }}</AlertDialogTitle>
        <AlertDialogDescription>{{
          t(
            recurrenceScopeState.projectSeriesOnly
              ? 'app.tasks.org.confirmSeries'
              : recurrenceScopeState.hasRecurrenceId
                ? 'app.tasks.scope.description'
                : 'app.tasks.scope.noRecurrenceId',
          )
        }}</AlertDialogDescription>
      </AlertDialogHeader>
      <RadioGroup v-model="selected" class="gap-3">
        <label class="flex items-center gap-2 text-sm">
          <RadioGroupItem value="this" :disabled="!recurrenceScopeState.hasRecurrenceId" />
          <span>{{ t('app.tasks.scope.this') }}</span>
        </label>
        <label class="flex items-center gap-2 text-sm">
          <RadioGroupItem
            value="this_and_future"
            :disabled="!recurrenceScopeState.hasRecurrenceId"
          />
          <span>{{ t('app.tasks.scope.thisAndFuture') }}</span>
        </label>
        <label class="flex items-center gap-2 text-sm">
          <RadioGroupItem value="all" />
          <span>{{ t('app.tasks.scope.all') }}</span>
        </label>
      </RadioGroup>
      <AlertDialogFooter class="flex-row sm:justify-end">
        <AlertDialogCancel @click="resolveRecurrenceScope(null)">
          {{ t('common.action.cancel') }}
        </AlertDialogCancel>
        <Button type="button" @click="confirm">{{ t('app.tasks.scope.confirm') }}</Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
