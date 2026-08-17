<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { fetchHealth, fetchVersion, type VersionInfo } from '@/api/system'

const version = ref<VersionInfo | null>(null)
const healthy = ref<boolean | null>(null)
const error = ref<string | null>(null)

onMounted(async () => {
  healthy.value = await fetchHealth()
  try {
    version.value = await fetchVersion()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  }
})
</script>

<template>
  <section class="mx-auto max-w-2xl px-6 py-12">
    <h1 class="text-content text-2xl font-semibold">系统状态</h1>

    <dl class="border-border-subtle mt-6 divide-y overflow-hidden rounded-md border text-sm">
      <div class="flex justify-between px-4 py-3">
        <dt class="text-content-muted">服务</dt>
        <dd class="text-content">
          <span v-if="healthy === null">检查中…</span>
          <span v-else-if="healthy" class="text-success">正常</span>
          <span v-else class="text-danger">不可用</span>
        </dd>
      </div>
      <div class="flex justify-between px-4 py-3">
        <dt class="text-content-muted">版本</dt>
        <dd class="text-content tabular-nums">{{ version?.version ?? '—' }}</dd>
      </div>
      <div class="flex justify-between px-4 py-3">
        <dt class="text-content-muted">Base URL</dt>
        <dd class="text-content">{{ version?.base_url ?? '—' }}</dd>
      </div>
    </dl>

    <p v-if="error" class="text-danger mt-4 text-xs">{{ error }}</p>

    <p class="border-border-subtle text-content-muted mt-10 border-t pt-4 text-xs">
      数据库连接、迁移版本、资源统计与后台任务状态在 Phase 9 接入，计划见
      <code class="text-content">docs/plan/phase-09-admin-web-ui.md</code>
    </p>
  </section>
</template>
