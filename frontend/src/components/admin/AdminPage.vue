<script setup lang="ts">
import ContentToolbar from '@/components/shell/ContentToolbar.vue'
import RestartWaitOverlay from '@/components/admin/RestartWaitOverlay.vue'
import { TooltipProvider } from '@/components/ui/tooltip'

defineProps<{
  title: string
}>()
</script>

<template>
  <TooltipProvider>
    <div class="flex min-h-0 flex-1 flex-col">
      <ContentToolbar>
        <h1 class="text-base font-medium">{{ title }}</h1>
        <div class="ml-auto flex items-center gap-2">
          <slot name="actions" />
        </div>
      </ContentToolbar>
      <div class="flex min-h-0 flex-1 flex-col gap-6 px-4 py-4 md:px-6">
        <slot />
      </div>
      <RestartWaitOverlay />
    </div>
  </TooltipProvider>
</template>
