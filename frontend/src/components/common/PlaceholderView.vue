<script setup lang="ts">
/**
 * 尚未实现的视图占位。每个占位都指向对应的阶段文档，
 * 这样打开页面就知道它属于哪一步、什么时候做。
 */
import { useI18n } from 'vue-i18n'

defineProps<{
  title: string
  phase: string
  planDoc: string
  summary: string
  items?: string[]
}>()

const { t } = useI18n()
</script>

<template>
  <section class="mx-auto max-w-2xl px-6 py-12">
    <p class="text-content-muted text-xs font-medium tracking-wide uppercase">{{ phase }}</p>
    <h1 class="text-content mt-2 text-2xl font-semibold">{{ title }}</h1>
    <p class="text-content-muted mt-3 text-sm leading-relaxed">{{ summary }}</p>

    <ul v-if="items?.length" class="text-content-muted mt-6 space-y-2 text-sm">
      <li v-for="item in items" :key="item" class="flex gap-2">
        <span class="text-border-subtle select-none">□</span>
        <span>{{ item }}</span>
      </li>
    </ul>

    <p class="border-border-subtle text-content-muted mt-8 border-t pt-4 text-xs">
      {{ t('common.placeholder.plan') }} <code class="text-content">{{ planDoc }}</code>
    </p>
  </section>
</template>
