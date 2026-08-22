<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useQueryClient } from '@tanstack/vue-query'
import { Monitor, Moon, PanelLeft, Plus, RefreshCw, Search, Sun } from '@lucide/vue'

import CreateMenu from '@/components/shell/CreateMenu.vue'
import UserMenu from '@/components/shell/UserMenu.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'
import { useSidebar } from '@/components/ui/sidebar'
import { modKeyLabel } from '@/composables/useHotkeys'
import { useUiStore } from '@/stores/ui'

defineProps<{
  variant: 'app' | 'admin'
}>()

const { t } = useI18n()
const ui = useUiStore()
const queryClient = useQueryClient()
const { toggleSidebar, isMobile } = useSidebar()

const sidebarLabel = computed(() =>
  isMobile.value ? t('app.shell.openSidebar') : t('app.shell.toggleSidebar'),
)

const themeLabel = computed(() => t(`app.settings.theme.${ui.theme}`))
const themeIcon = computed(() => {
  if (ui.theme === 'light') return Sun
  if (ui.theme === 'dark') return Moon
  return Monitor
})
const searchShortcut = computed(() => '/')
const sidebarShortcut = computed(() => `${modKeyLabel()}B`)
const topQuery = ref('')

function openSearch(query?: string): void {
  ui.openCommandPalette(query ?? topQuery.value)
}

function onTopQuery(event: Event): void {
  const value = (event.target as HTMLInputElement).value
  topQuery.value = value
  ui.openCommandPalette(value)
}

watch(
  () => ui.commandPaletteOpen,
  (open) => {
    if (!open) topQuery.value = ''
  },
)

function refresh(): void {
  void queryClient.invalidateQueries()
}
</script>

<template>
  <header
    class="bg-surface border-border-subtle z-topbar flex h-[calc(var(--topbar-height)+var(--safe-top))] shrink-0 items-center gap-2 border-b px-3 pt-[var(--safe-top)]"
  >
    <Button
      variant="ghost"
      size="icon"
      class="size-8"
      :aria-label="sidebarLabel"
      :aria-keyshortcuts="sidebarShortcut"
      @click="toggleSidebar"
    >
      <PanelLeft class="size-4" />
    </Button>

    <div class="flex min-w-0 items-center gap-2">
      <span class="text-content truncate text-sm font-semibold">{{ t('common.brand') }}</span>
      <Badge v-if="variant === 'admin'" variant="secondary">{{ t('admin.shell.badge') }}</Badge>
    </div>

    <div
      v-if="variant === 'app'"
      class="border-border-subtle mx-auto hidden h-8 w-full max-w-lg items-center gap-2 rounded-md border px-3 text-sm md:flex"
    >
      <Search class="text-content-muted size-4 shrink-0" />
      <input
        :value="topQuery"
        type="search"
        autocomplete="off"
        class="placeholder:text-content-muted min-w-0 flex-1 bg-transparent outline-none"
        :placeholder="t('app.shell.searchPlaceholder')"
        :aria-label="t('app.shell.searchPlaceholder')"
        @input="onTopQuery"
      />
      <Kbd>{{ searchShortcut }}</Kbd>
    </div>

    <div class="ml-auto flex items-center gap-1">
      <Button
        v-if="variant === 'app'"
        variant="ghost"
        size="icon"
        class="md:hidden"
        :aria-label="t('app.shell.searchHint')"
        @click="openSearch"
      >
        <Search class="size-4" />
      </Button>

      <CreateMenu v-if="variant === 'app'" surface="desktop">
        <Button size="sm" class="gap-1">
          <Plus class="size-4" />
          {{ t('app.shell.new') }}
        </Button>
      </CreateMenu>

      <Button
        variant="ghost"
        size="icon"
        class="size-8"
        :aria-label="t('app.shell.refresh')"
        aria-keyshortcuts="r"
        @click="refresh"
      >
        <RefreshCw class="size-4" />
      </Button>

      <Button
        variant="ghost"
        size="icon"
        class="size-8"
        :aria-label="themeLabel"
        @click="ui.cycleTheme()"
      >
        <component :is="themeIcon" class="size-4" />
      </Button>

      <UserMenu />
    </div>
  </header>
</template>
