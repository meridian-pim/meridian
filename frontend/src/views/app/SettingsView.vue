<script setup lang="ts">
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const ui = useUiStore()
const themes: { value: Theme; label: string }[] = [
  { value: 'auto', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
]
</script>

<template>
  <section class="mx-auto max-w-2xl px-6 py-12">
    <h1 class="text-content text-2xl font-semibold">设置</h1>

    <div class="mt-8">
      <h2 class="text-content text-sm font-medium">外观</h2>
      <div class="mt-3 flex gap-2">
        <button
          v-for="theme in themes"
          :key="theme.value"
          type="button"
          class="border-border-subtle rounded-md border px-3 py-1.5 text-sm transition-colors"
          :class="
            ui.theme === theme.value
              ? 'bg-brand text-brand-contrast border-transparent'
              : 'text-content-muted hover:text-content'
          "
          @click="ui.setTheme(theme.value)"
        >
          {{ theme.label }}
        </button>
      </div>
    </div>

    <p class="border-border-subtle text-content-muted mt-10 border-t pt-4 text-xs">
      时区、周起始日、DAV 应用密码等设置在 Phase 8 与 Phase 9 接入，计划见
      <code class="text-content">docs/plan/phase-08-user-web-ui.md</code>
    </p>
  </section>
</template>
