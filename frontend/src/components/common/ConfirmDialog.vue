<script setup lang="ts">
import { computed } from 'vue'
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
import { Button } from '@/components/ui/button'
import { buttonVariants } from '@/components/ui/button'
import {
  confirmState,
  resolveConfirm,
  resolveUnsaved,
  unsavedState,
} from '@/composables/useConfirm'
import { cn } from '@/lib/utils'

const { t } = useI18n()

const cancelLabel = computed(
  () => confirmState.options.cancelLabel || t('common.action.cancel'),
)

const unsavedCancelLabel = computed(
  () => unsavedState.options.cancelLabel || t('common.unsaved.cancel'),
)

function onOpenChange(open: boolean): void {
  if (!open && confirmState.resolve) resolveConfirm(false)
  confirmState.open = open
}

function onUnsavedOpenChange(open: boolean): void {
  if (!open && unsavedState.resolve) resolveUnsaved('cancel')
  unsavedState.open = open
}
</script>

<template>
  <AlertDialog :open="confirmState.open" @update:open="onOpenChange">
    <AlertDialogContent class="z-overlay">
      <AlertDialogHeader>
        <AlertDialogTitle>{{ confirmState.options.title }}</AlertDialogTitle>
        <AlertDialogDescription>{{ confirmState.options.description }}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter class="flex-row sm:justify-end">
        <AlertDialogCancel @click="resolveConfirm(false)">{{ cancelLabel }}</AlertDialogCancel>
        <AlertDialogAction
          :class="
            cn(confirmState.options.destructive && buttonVariants({ variant: 'destructive' }))
          "
          @click="resolveConfirm(true)"
        >
          {{ confirmState.options.confirmLabel }}
        </AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>

  <AlertDialog :open="unsavedState.open" @update:open="onUnsavedOpenChange">
    <AlertDialogContent class="z-overlay" data-testid="unsaved-dialog">
      <AlertDialogHeader>
        <AlertDialogTitle>{{ unsavedState.options.title }}</AlertDialogTitle>
        <AlertDialogDescription>{{ unsavedState.options.description }}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter class="flex-row flex-wrap sm:justify-end">
        <Button
          type="button"
          variant="outline"
          data-testid="unsaved-cancel"
          @click="resolveUnsaved('cancel')"
        >
          {{ unsavedCancelLabel }}
        </Button>
        <Button
          type="button"
          variant="destructive"
          data-testid="unsaved-discard"
          @click="resolveUnsaved('discard')"
        >
          {{ unsavedState.options.discardLabel }}
        </Button>
        <Button type="button" data-testid="unsaved-save" @click="resolveUnsaved('save')">
          {{ unsavedState.options.saveLabel }}
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>
</template>
