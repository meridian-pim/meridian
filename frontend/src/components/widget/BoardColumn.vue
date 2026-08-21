<script setup lang="ts">
defineProps<{
  title: string
}>()
</script>

<template>
  <section class="flex min-h-0 min-w-0 flex-col">
    <h2 class="text-content-muted shrink-0 px-3 pt-2 text-[11px] font-medium tracking-wide uppercase">
      {{ title }}
    </h2>
    <div class="min-h-0 flex-1 overflow-auto px-1 py-1">
      <slot />
    </div>
  </section>
</template>
