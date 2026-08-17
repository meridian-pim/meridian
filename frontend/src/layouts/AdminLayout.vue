<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const nav = [
  { name: 'admin-system', label: '系统状态' },
  { name: 'admin-users', label: '用户与凭证' },
  { name: 'admin-dav', label: 'DAV 集合' },
  { name: 'admin-external-sync', label: '外部同步' },
  { name: 'admin-history', label: '全局历史' },
  { name: 'admin-jobs', label: '后台任务' },
  { name: 'admin-debug', label: 'DAV 调试' },
]

const title = computed(() => (route.meta.title as string | undefined) ?? '管理')
</script>

<template>
  <div class="bg-surface-sunken flex h-dvh">
    <aside class="bg-surface border-border-subtle flex w-56 shrink-0 flex-col border-r">
      <div class="border-border-subtle flex h-14 items-center gap-2 border-b px-4">
        <span class="text-content-muted font-semibold">Meridian 管理</span>
      </div>

      <nav class="flex-1 space-y-1 p-2">
        <RouterLink
          v-for="item in nav"
          :key="item.name"
          :to="{ name: item.name }"
          class="text-content-muted hover:bg-surface-sunken block rounded-md px-3 py-2 text-sm transition-colors"
          active-class="bg-surface-sunken text-content font-medium"
        >
          {{ item.label }}
        </RouterLink>
      </nav>

      <div class="border-border-subtle border-t p-2">
        <RouterLink
          :to="{ name: 'app-overview' }"
          class="text-content-muted hover:bg-surface-sunken block rounded-md px-3 py-2 text-sm"
        >
          ← 返回应用
        </RouterLink>
      </div>
    </aside>

    <div class="flex min-w-0 flex-1 flex-col">
      <header class="bg-surface border-border-subtle flex h-14 shrink-0 items-center border-b px-4">
        <h1 class="text-content text-sm font-medium">{{ title }}</h1>
      </header>

      <main class="min-h-0 flex-1 overflow-auto">
        <RouterView />
      </main>
    </div>
  </div>
</template>
