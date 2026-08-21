<script setup lang="ts">
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'

defineProps<{
  open: boolean
  split: boolean
  ariaLabel?: string
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
}>()
</script>

<template>
  <aside
    v-if="split && open"
    class="border-border-subtle bg-surface flex h-full w-[clamp(24rem,34vw,36rem)] shrink-0 flex-col overflow-hidden border-l"
    :aria-label="ariaLabel"
  >
    <slot />
  </aside>
  <Dialog v-else :open="open" @update:open="emit('update:open', $event)">
    <DialogContent
      class="z-overlay flex h-[min(42rem,90dvh)] w-full flex-col overflow-hidden p-0 sm:max-w-3xl"
      :show-close-button="false"
      data-testid="detail-dialog"
    >
      <DialogTitle class="sr-only">{{ ariaLabel }}</DialogTitle>
      <DialogDescription class="sr-only">{{ ariaLabel }}</DialogDescription>
      <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
        <slot />
      </div>
    </DialogContent>
  </Dialog>
</template>
