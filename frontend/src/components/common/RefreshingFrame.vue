<script setup lang="ts">
/**
 * 已有数据正在刷新：不卸载 DOM、不换骨架，只就地淡化（docs/11 7.6）。
 */
defineProps<{
  refreshing: boolean
}>()
</script>

<template>
  <div :class="refreshing && 'pointer-events-none opacity-60'" :aria-busy="refreshing">
    <slot />
  </div>
</template>
