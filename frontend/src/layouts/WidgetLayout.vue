<script setup lang="ts">
/**
 * Widget 布局：无侧边栏、无导航、极小内边距。
 * 目标尺寸 400×300 起。
 *
 * 硬约束：本布局与 views/widget 下的组件**不允许** import /app 下的组件 ——
 * Widget 必须能独立瘦身，见 docs/06-conventions.md 第 4 节。
 */
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const route = useRoute()
const ui = useUiStore()

const now = ref(new Date())
let timer: number | undefined

// 分钟级更新即可，不用秒级定时器
function scheduleTick(): void {
  const msToNextMinute = 60_000 - (Date.now() % 60_000)
  timer = window.setTimeout(() => {
    now.value = new Date()
    scheduleTick()
  }, msToNextMinute)
}

onMounted(() => {
  const theme = route.query.theme as Theme | undefined
  if (theme === 'dark' || theme === 'light' || theme === 'auto') ui.setTheme(theme)
  scheduleTick()
})

onUnmounted(() => {
  if (timer !== undefined) window.clearTimeout(timer)
})

const dateLabel = () =>
  now.value.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric' })

const timeLabel = () =>
  now.value.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', hour12: false })
</script>

<template>
  <div class="widget-root bg-surface text-content flex h-dvh flex-col overflow-hidden text-[13px]">
    <header
      class="border-border-subtle flex shrink-0 items-baseline justify-between border-b px-3 py-2"
    >
      <span class="font-medium">{{ dateLabel() }}</span>
      <span class="text-content-muted tabular-nums">{{ timeLabel() }}</span>
    </header>

    <main class="min-h-0 flex-1 overflow-auto">
      <RouterView />
    </main>
  </div>
</template>
