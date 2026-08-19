<script setup lang="ts">
import type { HTMLAttributes } from 'vue'

import { cn } from '@/lib/utils'

const props = defineProps<{
  class?: HTMLAttributes['class']
}>()
</script>

<template>
  <div
    data-slot="content-toolbar"
    :class="
      cn(
        'bg-surface border-border-subtle sticky top-0 z-sticky flex h-(--toolbar-height) shrink-0 items-center gap-2 overflow-x-auto border-b px-4',
        props.class,
      )
    "
  >
    <slot />
  </div>
</template>
