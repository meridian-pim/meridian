<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import {
  nextTick,
  onMounted,
  onUnmounted,
  provide,
  shallowRef,
  defineAsyncComponent,
  computed,
  ref,
  toRef,
  watch,
} from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft } from '@lucide/vue'

import { fetchAdminSettings, fetchAdminSystem, isDavDebugEnabled } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import AppBreadcrumb from '@/components/shell/AppBreadcrumb.vue'
import AppSidebar from '@/components/shell/AppSidebar.vue'
import AppTopbar from '@/components/shell/AppTopbar.vue'
import CommandPalette from '@/components/shell/CommandPalette.vue'
import CreateFab from '@/components/shell/CreateFab.vue'
import { quickSource, type QuickContext } from './quickContext'
import MobileTabBar from '@/components/shell/MobileTabBar.vue'
import PendingRestartBanner from '@/components/shell/PendingRestartBanner.vue'
import ShellSidebarProvider from '@/components/shell/ShellSidebarProvider.vue'
import SkipLink from '@/components/shell/SkipLink.vue'
import FocusModeOverlay from '@/components/time/FocusModeOverlay.vue'
import {
  ADMIN_DEBUG_NAV,
  ADMIN_PRIMARY_NAV,
  APP_FOOTER_NAV,
  APP_PRIMARY_NAV,
} from '@/components/shell/nav'
import type { ShellNavItem } from '@/components/shell/nav'
import { SidebarInset } from '@/components/ui/sidebar'
import { useFocusMode } from '@/composables/useFocusMode'
import { isOverlayLayerOpen, useHotkeys } from '@/composables/useHotkeys'
import { refreshSync } from '@/composables/useLiveInvalidation'
import { usePageMotion } from '@/composables/usePageMotion'
import { todayInZone } from '@/lib/datetime'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{
  variant: 'app' | 'admin'
  collectionsLabelKey?: string
}>()

const QuickCreate = defineAsyncComponent(() => import('./QuickCreate.vue'))
const source = shallowRef<() => QuickContext>()
provide(quickSource, source)
const ui = useUiStore()
const initialContext = shallowRef<QuickContext>({})
watch(
  () => ui.quickOpen,
  (open) => {
    if (open) initialContext.value = source.value?.() ?? {}
  },
  { flush: 'sync' },
)
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const focusMode = useFocusMode()

const mainContent = ref<HTMLElement | null>(null)
const enterPage = usePageMotion()
// 仅路由名称变化触发，筛选、日期和详情更新保留当前视口。
watch(
  () => route.name,
  () => enterPage(mainContent.value),
  { flush: 'post' },
)

const isAdmin = toRef(() => props.variant === 'admin')

async function recheckAdmin(): Promise<void> {
  if (!isAdmin.value) return
  try {
    await auth.fetchMe(true)
  } catch {
    // 身份可能已更新，随后读取本机缓存才失败。失权仍需离开管理页面。
    if (auth.isAdmin) return
  }
  if (!auth.isAdmin) {
    queryClient.removeQueries({ queryKey: queryKeys.admin.all })
    // 先卸载已失权的编辑器，避免草稿守卫阻止离开管理页。
    await nextTick()
    await router.replace({ name: auth.user ? 'forbidden' : 'login' })
    return
  }
  await queryClient.invalidateQueries({ queryKey: queryKeys.admin.all })
}
onMounted(() => {
  if (isAdmin.value) window.addEventListener('online', recheckAdmin)
})
onUnmounted(() => window.removeEventListener('online', recheckAdmin))

const settingsQuery = useQuery({
  queryKey: queryKeys.admin.settings,
  queryFn: ({ signal }) => fetchAdminSettings(signal),
  enabled: isAdmin,
})

const systemQuery = useQuery({
  queryKey: queryKeys.admin.system,
  queryFn: ({ signal }) => fetchAdminSystem(signal),
  enabled: isAdmin,
})

const primary = computed<ShellNavItem[]>(() => {
  if (props.variant === 'app') return [...APP_PRIMARY_NAV]
  const items = [...ADMIN_PRIMARY_NAV]
  if (isDavDebugEnabled(settingsQuery.data.value)) items.push(ADMIN_DEBUG_NAV)
  return items
})

const footer = computed<ShellNavItem[]>(() => {
  if (props.variant === 'app') return [...APP_FOOTER_NAV]
  return [
    {
      name: 'app-overview',
      titleKey: 'admin.shell.backToApp',
      icon: ArrowLeft,
    },
  ]
})

const sidebarOpen = computed({
  get: () => !ui.sidebarCollapsed,
  set: (open: boolean) => ui.setSidebarCollapsed(!open),
})

const shellOffset = computed(() => {
  const pending = systemQuery.data.value?.pending_restart ?? []
  if (props.variant === 'admin' && pending.length > 0) {
    return 'calc(var(--topbar-height) + var(--safe-top) + var(--toolbar-height))'
  }
  return 'calc(var(--topbar-height) + var(--safe-top))'
})

useHotkeys(
  {
    command: () => ui.openCommandPalette(),
    commandSlash: () => ui.openCommandPalette(),
    escape: () => {
      if (ui.commandPaletteOpen) {
        ui.closeCommandPalette()
        return true
      }
      if (ui.createMenuOpen) {
        ui.createMenuOpen = false
        return true
      }
      if (props.variant === 'app' && focusMode.open.value) {
        // Reka 下拉 / 弹层开着时 Esc 先交给它们，不要直接关专注模式。
        if (isOverlayLayerOpen()) return false
        focusMode.closeFocus()
        return true
      }
      return false
    },
    create: () => {
      if (props.variant !== 'app' || readOnly.value) return
      if (document.querySelector('[role="menu"]')) return
      ui.quickOpen = true
    },
    today: () => {
      const date = todayInZone(auth.user?.default_tzid ?? 'UTC')
      const view =
        route.name === 'app-calendar' && typeof route.query.view === 'string'
          ? route.query.view
          : undefined
      void router.push({ name: 'app-calendar', query: view ? { date, view } : { date } })
    },
    refresh: () => {
      if (isAdmin.value) void recheckAdmin()
      else void refreshSync(queryClient)
    },
  },
  { asDefault: true },
)
</script>

<template>
  <div
    class="bg-surface flex h-dvh flex-col overflow-hidden"
    :style="{ '--shell-offset': shellOffset }"
  >
    <SkipLink />
    <!--
      Topbar must live inside the sidebar provider: the hamburger and mobile
      tab bar call useSidebar(). The provider is a column so the 52px topbar
      stays full-width; sidebar + inset stay a row underneath.
    -->
    <ShellSidebarProvider v-model:open="sidebarOpen" class="flex min-h-0 flex-1 flex-col">
      <AppTopbar :variant="variant" @admin-refresh="recheckAdmin" />
      <div
        v-if="readOnly"
        role="status"
        data-testid="offline-banner"
        class="bg-surface-sunken text-content flex shrink-0 flex-wrap items-center justify-center gap-x-3 px-3 py-1 text-sm"
      >
        {{ $t('app.shell.sync.readOnly') }}
        <button
          type="button"
          class="underline"
          @click="isAdmin ? recheckAdmin() : refreshSync(queryClient)"
        >
          {{ $t('common.action.retry') }}
        </button>
      </div>
      <PendingRestartBanner v-if="variant === 'admin'" />
      <div class="flex min-h-0 min-w-0 flex-1">
        <AppSidebar
          :variant="variant"
          :primary="primary"
          :footer="footer"
          :collections-label-key="collectionsLabelKey"
        >
          <template v-if="$slots.collections" #collections>
            <slot name="collections" />
          </template>
          <template v-if="$slots['collections-select-all']" #collections-select-all>
            <slot name="collections-select-all" />
          </template>
        </AppSidebar>
        <SidebarInset class="min-h-0 min-w-0 overflow-hidden">
          <div class="flex min-h-0 flex-1 flex-col overflow-hidden">
            <div v-if="variant === 'admin'" class="px-4 py-2 md:px-6">
              <AppBreadcrumb />
            </div>
            <slot name="toolbar" />
            <main
              ref="mainContent"
              id="main-content"
              tabindex="-1"
              class="min-h-0 flex-1 overflow-auto"
              :class="variant === 'app' && 'pb-[var(--fab-clearance)] md:pb-0'"
            >
              <slot />
            </main>
          </div>
          <MobileTabBar v-if="variant === 'app'" />
        </SidebarInset>
        <CreateFab
          v-if="
            variant === 'app' &&
            route.name !== 'app-plugin-settings' &&
            route.name !== 'app-plugin-settings-detail'
          "
        />
      </div>
    </ShellSidebarProvider>
    <QuickCreate v-if="variant === 'app' && ui.quickOpen" :context="initialContext" />
    <CommandPalette />
    <FocusModeOverlay v-if="variant === 'app'" />
  </div>
</template>
