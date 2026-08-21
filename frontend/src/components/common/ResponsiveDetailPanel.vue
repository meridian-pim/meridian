<script setup lang="ts">
import {
  Drawer,
  DrawerContent,
} from '@/components/ui/drawer'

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
  <Drawer
    v-else
    :open="open"
    direction="right"
    @update:open="emit('update:open', $event)"
  >
    <DrawerContent
      class="z-overlay !h-dvh !max-h-dvh !w-[92vw] !max-w-xl rounded-none sm:!w-full"
    >
      <slot />
    </DrawerContent>
  </Drawer>
</template>
