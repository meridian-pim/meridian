<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchVersion, type VersionInfo } from '@/api/system'

const info = ref<VersionInfo | null>(null)

onMounted(async () => {
  try {
    const version = await fetchVersion()
    if (version.dev_watermark) info.value = version
  } catch {
    // 水印失败就不要打扰页面
  }
})
</script>

<template>
  <div
    v-if="info"
    class="pointer-events-none fixed right-2 z-[55] select-none overflow-hidden rounded-md px-2 py-1.5"
    style="bottom: max(0.5rem, var(--safe-bottom))"
    aria-hidden="true"
  >
    <span
      class="text-content/8 absolute -right-1 -bottom-3 rotate-[-18deg] text-5xl font-black tracking-widest"
    >
      DEV
    </span>
    <div class="text-content-muted relative space-y-0.5 font-mono text-[10px] leading-tight">
      <p class="text-content font-sans text-[11px] font-semibold tracking-wide">DEV</p>
      <p>{{ info.name }} {{ info.version }}</p>
      <p v-if="info.git_commit">{{ info.git_commit.slice(0, 7) }}</p>
      <p v-if="info.python">Python {{ info.python }} · {{ info.platform }}</p>
      <p v-if="info.hostname">{{ info.hostname }}</p>
      <p v-if="info.base_url" class="max-w-40 truncate">{{ info.base_url }}</p>
    </div>
  </div>
</template>
