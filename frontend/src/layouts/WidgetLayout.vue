<script setup lang="ts">
/**
 * Widget 布局：无侧边栏、无导航。时钟与内容在 TodayView 里按容器查询排布。
 *
 * 硬约束：本布局与 views/widget 下的组件**不允许** import /app 下的组件 ——
 * Widget 必须能独立瘦身，见 docs/06-conventions.md 第 4 节。
 */
import { onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'

import { readWidgetBearer } from '@/api/client'
import { createWidgetSession } from '@/api/widget'
import AutomationSecurityBanner from '@/components/common/AutomationSecurityBanner.vue'
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'
import { useWidgetAuthStore } from '@/stores/widgetAuth'

const route = useRoute()
const ui = useUiStore()
const widgetAuth = useWidgetAuthStore()

widgetAuth.ingestFromLocation()

function themeFromValue(value: unknown): Theme | null {
  const raw = Array.isArray(value) ? value[0] : value
  if (raw === 'light' || raw === 'dark' || raw === 'auto') return raw
  return null
}

function themeFromHash(): Theme | null {
  const raw = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return themeFromValue(new URLSearchParams(raw).get('theme'))
}

function applyPreviewTheme(): void {
  const theme = themeFromValue(route.query.theme) ?? themeFromHash()
  if (theme) ui.previewTheme(theme)
}

watch(
  () => [route.query.theme, route.hash] as const,
  () => applyPreviewTheme(),
  { immediate: true },
)

onMounted(() => {
  widgetAuth.ingestFromLocation()
  applyPreviewTheme()
  const token = readWidgetBearer()
  if (token) void createWidgetSession(token).catch(() => undefined)
})
</script>

<template>
  <div
    class="widget-root bg-surface text-content flex h-dvh min-h-0 flex-col overflow-hidden text-[13px]"
    data-testid="widget-root"
  >
    <AutomationSecurityBanner />
    <div class="min-h-0 flex-1">
      <RouterView />
    </div>
  </div>
</template>
