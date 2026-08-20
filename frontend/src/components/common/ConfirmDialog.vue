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
import { buttonVariants } from '@/components/ui/button'
import { confirmState, resolveConfirm } from '@/composables/useConfirm'
import { cn } from '@/lib/utils'

const { t } = useI18n()

const cancelLabel = computed(
  () => confirmState.options.cancelLabel || t('common.action.cancel'),
)

function onOpenChange(open: boolean): void {
  if (!open && confirmState.resolve) resolveConfirm(false)
  confirmState.open = open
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
</template>
