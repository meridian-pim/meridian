<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { CalendarPlus, Moon, PanelLeft, Plus, Search, SquareCheckBig, Sun, UserPlus } from '@lucide/vue'

import UserMenu from '@/components/shell/UserMenu.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Kbd } from '@/components/ui/kbd'
import { useSidebar } from '@/components/ui/sidebar'
import { modKeyLabel } from '@/composables/useHotkeys'
import { useUiStore } from '@/stores/ui'

defineProps<{
  variant: 'app' | 'admin'
}>()

const { t } = useI18n()
const router = useRouter()
const ui = useUiStore()
const { toggleSidebar, isMobile } = useSidebar()

const sidebarLabel = computed(() =>
  isMobile.value ? t('app.shell.openSidebar') : t('app.shell.toggleSidebar'),
)

const themeLabel = computed(() => t('app.shell.toggleTheme'))
const themeIcon = computed(() => (ui.theme === 'light' ? Sun : Moon))
const searchShortcut = computed(() => '/')
const sidebarShortcut = computed(() => `${modKeyLabel()}B`)

function openSearch(): void {
  ui.openCommandPalette()
}

function goNew(kind: 'event' | 'task' | 'contact'): void {
  const map = {
    event: { name: 'app-calendar', query: { new: '1' } },
    task: { name: 'app-tasks', query: { new: '1' } },
    contact: { name: 'app-contacts', query: { new: '1' } },
  } as const
  void router.push(map[kind])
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

    <button
      v-if="variant === 'app'"
      type="button"
      class="border-border-subtle text-content-muted hover:bg-surface-sunken mx-auto hidden h-8 w-full max-w-lg items-center gap-2 rounded-md border px-3 text-sm md:flex"
      @click="openSearch"
    >
      <Search class="size-4 shrink-0" />
      <span class="flex-1 truncate text-left">{{ t('app.shell.searchPlaceholder') }}</span>
      <Kbd>{{ searchShortcut }}</Kbd>
    </button>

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

      <DropdownMenu v-if="variant === 'app'" v-model:open="ui.createMenuOpen">
        <DropdownMenuTrigger as-child>
          <Button size="sm" class="hidden gap-1 md:inline-flex">
            <Plus class="size-4" />
            {{ t('app.shell.new') }}
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem @select="goNew('event')">
            <CalendarPlus class="size-4" />
            {{ t('app.shell.newEvent') }}
          </DropdownMenuItem>
          <DropdownMenuItem @select="goNew('task')">
            <SquareCheckBig class="size-4" />
            {{ t('app.shell.newTask') }}
          </DropdownMenuItem>
          <DropdownMenuItem @select="goNew('contact')">
            <UserPlus class="size-4" />
            {{ t('app.shell.newContact') }}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <Button variant="ghost" size="icon" class="size-8" :aria-label="themeLabel" @click="ui.cycleTheme()">
        <component :is="themeIcon" class="size-4" />
      </Button>

      <UserMenu />
    </div>
  </header>
</template>
