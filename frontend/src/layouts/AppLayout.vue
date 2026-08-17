<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { useUiStore } from '@/stores/ui'

const route = useRoute()
const ui = useUiStore()

const nav = [
  { name: 'app-overview', label: '今日', icon: '◷' },
  { name: 'app-calendar', label: '日历', icon: '▦' },
  { name: 'app-tasks', label: '待办', icon: '☑' },
  { name: 'app-contacts', label: '联系人', icon: '☺' },
  { name: 'app-search', label: '搜索', icon: '⌕' },
  { name: 'app-trash', label: '回收站', icon: '⌫' },
]

const title = computed(() => (route.meta.title as string | undefined) ?? 'Meridian')
</script>

<template>
  <div class="bg-surface-sunken flex h-dvh">
    <aside
      v-show="ui.sidebarOpen"
      class="bg-surface border-border-subtle hidden w-56 shrink-0 flex-col border-r md:flex"
    >
      <div class="border-border-subtle flex h-14 items-center gap-2 border-b px-4">
        <span class="text-brand text-lg">◈</span>
        <span class="text-content font-semibold">Meridian</span>
      </div>

      <nav class="flex-1 space-y-1 p-2">
        <RouterLink
          v-for="item in nav"
          :key="item.name"
          :to="{ name: item.name }"
          class="text-content-muted hover:bg-surface-sunken flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors"
          active-class="bg-surface-sunken text-content font-medium"
        >
          <span class="w-4 text-center select-none">{{ item.icon }}</span>
          {{ item.label }}
        </RouterLink>
      </nav>

      <div class="border-border-subtle border-t p-2">
        <RouterLink
          :to="{ name: 'app-settings' }"
          class="text-content-muted hover:bg-surface-sunken flex items-center gap-3 rounded-md px-3 py-2 text-sm"
        >
          <span class="w-4 text-center select-none">⚙</span>
          设置
        </RouterLink>
      </div>
    </aside>

    <div class="flex min-w-0 flex-1 flex-col">
      <header
        class="bg-surface border-border-subtle flex h-14 shrink-0 items-center gap-3 border-b px-4"
      >
        <button
          type="button"
          class="text-content-muted hover:text-content md:hidden"
          aria-label="切换侧边栏"
          @click="ui.toggleSidebar()"
        >
          ☰
        </button>

        <h1 class="text-content text-sm font-medium">{{ title }}</h1>

        <div class="flex-1" />

        <!-- Phase 8：全局搜索框（/ 唤起），跨 Event / Todo / Contact -->
        <RouterLink
          :to="{ name: 'app-search' }"
          class="text-content-muted border-border-subtle hover:text-content rounded-md border px-3 py-1.5 text-xs"
        >
          搜索 <kbd class="text-content-muted ml-1">/</kbd>
        </RouterLink>
      </header>

      <main class="min-h-0 flex-1 overflow-auto">
        <RouterView />
      </main>
    </div>
  </div>
</template>
