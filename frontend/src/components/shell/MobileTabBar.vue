<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Ellipsis } from '@lucide/vue'

import { useSidebar } from '@/components/ui/sidebar'
import { APP_FOOTER_NAV, MOBILE_TAB_NAV } from '@/components/shell/nav'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const ui = useUiStore()
const { setOpenMobile } = useSidebar()

const items = MOBILE_TAB_NAV

function isActive(name: string): boolean {
  return route.name === name
}

const moreActive = computed(
  () =>
    APP_FOOTER_NAV.some((item) => item.name === route.name) ||
    route.path === '/app/settings' ||
    route.path.startsWith('/app/settings/') ||
    ui.commandPaletteOpen,
)

const moreLabel = computed(() => t('common.more'))
</script>

<template>
  <nav
    class="bg-surface border-border-subtle z-topbar flex h-[calc(var(--mobile-tabbar-height)+var(--safe-bottom))] shrink-0 items-stretch border-t pb-[var(--safe-bottom)] md:hidden"
    :aria-label="t('common.mobileNav')"
  >
    <RouterLink
      v-for="item in items"
      :key="item.name"
      :to="{ name: item.name }"
      class="text-content-muted flex flex-1 flex-col items-center justify-center gap-1 text-xs"
      :class="isActive(item.name) && 'text-brand'"
      :aria-current="isActive(item.name) ? 'page' : undefined"
    >
      <component :is="item.icon" class="size-4" />
      <span>{{ t(item.titleKey) }}</span>
    </RouterLink>
    <button
      type="button"
      class="text-content-muted flex flex-1 flex-col items-center justify-center gap-1 text-xs"
      :class="moreActive && 'text-brand'"
      :aria-label="moreLabel"
      :aria-current="moreActive ? 'page' : undefined"
      @click="setOpenMobile(true)"
    >
      <Ellipsis class="size-4" />
      <span>{{ moreLabel }}</span>
    </button>
  </nav>
</template>
