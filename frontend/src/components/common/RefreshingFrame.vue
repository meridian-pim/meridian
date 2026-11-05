<script setup lang="ts">
/**
 * 已有数据正在刷新：不卸载 DOM、不换骨架，只就地淡化（docs/11 7.6）。
 * 只给「用户换了 queryKey」（翻月、换筛选）把 refreshing 设为 true；
 * 轮询、window focus、invalidate 不要禁点。
 */
defineProps<{
  refreshing: boolean
}>()
</script>

<template>
  <div
    class="duration-base"
    :class="
      refreshing ? 'pointer-events-none opacity-60' : 'animate-in fade-in-0 slide-in-from-bottom-1'
    "
    :aria-busy="refreshing"
  >
    <slot />
  </div>
</template>
