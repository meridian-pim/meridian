<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  AlertDialog,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import {
  confirmState,
  resolveConfirm,
  resolveUnsaved,
  unsavedState,
} from '@/composables/useConfirm'

const { t } = useI18n()

const cancelLabel = computed(
  () => confirmState.options.cancelLabel || t('common.action.cancel'),
)

const unsavedCancelLabel = computed(
  () => unsavedState.options.cancelLabel || t('common.unsaved.cancel'),
)

function onOpenChange(open: boolean): void {
  if (open) {
    confirmState.open = true
    return
  }
  confirmState.open = false
  // AlertDialog 关层（Esc/遮罩）可能先于按钮 @click；推迟取消，让确定钮先 resolve。
  queueMicrotask(() => {
    if (confirmState.resolve) resolveConfirm(false)
  })
}

function onUnsavedOpenChange(open: boolean): void {
  if (open) {
    unsavedState.open = true
    return
  }
  unsavedState.open = false
  queueMicrotask(() => {
    if (unsavedState.resolve) resolveUnsaved('cancel')
  })
}
</script>

<template>
  <AlertDialog :open="confirmState.open" @update:open="onOpenChange">
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{{ confirmState.options.title }}</AlertDialogTitle>
        <AlertDialogDescription>{{ confirmState.options.description }}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter class="flex-row sm:justify-end">
        <Button
          type="button"
          variant="outline"
          data-testid="confirm-cancel"
          @click="resolveConfirm(false)"
        >
          {{ cancelLabel }}
        </Button>
        <Button
          type="button"
          :variant="confirmState.options.destructive ? 'destructive' : 'default'"
          data-testid="confirm-ok"
          @click="resolveConfirm(true)"
        >
          {{ confirmState.options.confirmLabel }}
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>

  <AlertDialog :open="unsavedState.open" @update:open="onUnsavedOpenChange">
    <AlertDialogContent data-testid="unsaved-dialog">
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
