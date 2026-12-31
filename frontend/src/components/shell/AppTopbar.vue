<script setup lang="ts">
import { readOnly } from '@/lib/offlineAccess'
import { useMediaQuery } from '@vueuse/core'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { useIsFetching, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ChevronDown, Monitor, Moon, PanelLeft, Plus, RefreshCw, Search, Sun } from '@lucide/vue'

import { fetchHealth } from '@/api/system'
import { queryKeys } from '@/api/queryKeys'
import CreateMenu from '@/components/shell/CreateMenu.vue'
import UserMenu from '@/components/shell/UserMenu.vue'
import FocusModeButton from '@/components/time/FocusModeButton.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Separator } from '@/components/ui/separator'
import { useSidebar } from '@/components/ui/sidebar'
import { modKeyLabel } from '@/composables/useHotkeys'
import { reconnectSync, refreshSync, syncStatus } from '@/composables/useLiveInvalidation'
import { useUiStore } from '@/stores/ui'
import { offlineState } from '@/lib/offlineState'

const emit = defineEmits<{ adminRefresh: [] }>()
const props = defineProps<{
  variant: 'app' | 'admin'
}>()

const { t } = useI18n()
const desktop = useMediaQuery('(min-width: 768px)')
const ui = useUiStore()
const queryClient = useQueryClient()
const { toggleSidebar, isMobile } = useSidebar()

const sidebarLabel = computed(() =>
  isMobile.value ? t('app.shell.openSidebar') : t('app.shell.toggleSidebar'),
)
const healthQuery = useQuery({
  queryKey: queryKeys.system.health,
  queryFn: fetchHealth,
  refetchInterval: props.variant === 'admin' ? 30_000 : false,
  enabled: props.variant === 'admin',
  retry: false,
})
const fetching = useIsFetching()
const connectionState = computed(() => {
  if (props.variant === 'app')
    return syncStatus.connection === 'connecting' ? 'checking' : syncStatus.connection
  if (healthQuery.isPending.value || healthQuery.isFetching.value) return 'checking'
  return healthQuery.data.value === true ? 'connected' : 'disconnected'
})
const relativeTimeNow = ref(Date.now())
const syncMenuOpen = ref(false)
const relativeSyncTime = computed(() => {
  const timestamp = syncStatus.lastFullSyncedAt
  if (timestamp == null) return t('app.shell.sync.never')

  const seconds = Math.max(0, Math.floor((relativeTimeNow.value - timestamp) / 1000))
  if (seconds < 5) return t('app.shell.sync.justNow')
  if (seconds < 60) return t('app.shell.sync.secondsAgo', { count: seconds })

  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return t('app.shell.sync.minutesAgo', { count: minutes })
  return t('app.shell.sync.hoursAgo', { count: Math.floor(minutes / 60) })
})

watch(syncMenuOpen, (open) => {
  if (open && props.variant === 'admin') void healthQuery.refetch()
})

const themeLabel = computed(() => t(`app.settings.theme.${ui.theme}`))
const themeIcon = computed(() => {
  if (ui.theme === 'light') return Sun
  if (ui.theme === 'dark') return Moon
  return Monitor
})
const searchShortcut = computed(() => '/')
const sidebarShortcut = computed(() => `${modKeyLabel()}B`)

function openSearch(): void {
  ui.openCommandPalette()
}

function onTopQuery(event: Event): void {
  ui.openCommandPalette((event.target as HTMLInputElement).value)
}

function refresh(): void {
  if (props.variant === 'admin') return emit('adminRefresh')
  if (syncStatus.connection !== 'connected') reconnectSync()
  void refreshSync(queryClient)
}

function syncTimeTitle(): string | undefined {
  if (syncStatus.lastFullSyncedAt == null) return undefined
  return new Date(syncStatus.lastFullSyncedAt).toLocaleString()
}

let relativeTimeTimer: number | undefined

onMounted(() => {
  if (props.variant === 'app') {
    relativeTimeTimer = window.setInterval(() => {
      relativeTimeNow.value = Date.now()
    }, 1000)
  }
})

onUnmounted(() => {
  if (relativeTimeTimer != null) window.clearInterval(relativeTimeTimer)
})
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
        :value="ui.commandQuery"
        type="search"
        autocomplete="off"
        class="placeholder:text-content-muted min-w-0 flex-1 bg-transparent outline-none"
        :placeholder="t('app.shell.searchPlaceholder')"
        :aria-label="t('app.shell.searchPlaceholder')"
        @focus="openSearch"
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

      <div v-if="variant === 'app' && desktop" class="hidden md:flex">
        <Button
          size="sm"
          class="gap-1 rounded-r-none"
          :title="t('app.quick.title') + ' (C)'"
          :disabled="readOnly"
          @click="ui.quickOpen = true"
        >
          <Plus class="size-4" /> {{ t('app.shell.new') }}
        </Button>
        <CreateMenu surface="desktop">
          <Button
            size="sm"
            class="rounded-l-none border-l border-current/20 px-1"
            :disabled="readOnly"
            :aria-label="t('app.quick.full')"
            :title="t('app.quick.full')"
            ><ChevronDown
          /></Button>
        </CreateMenu>
      </div>

      <FocusModeButton v-if="variant === 'app'" />

      <Popover v-model:open="syncMenuOpen">
        <PopoverTrigger as-child>
          <Button
            variant="ghost"
            size="icon"
            class="size-8"
            :aria-label="t('app.shell.sync.open')"
            aria-keyshortcuts="r"
          >
            <RefreshCw
              :class="
                (syncStatus.isSyncing ||
                  fetching > 0 ||
                  (variant === 'app' && syncStatus.connection === 'connecting')) &&
                'animate-spin'
              "
            />
          </Button>
        </PopoverTrigger>
        <PopoverContent align="end" class="w-80 p-0" data-testid="sync-status-menu">
          <div class="flex flex-col gap-3 p-4">
            <div class="flex items-center justify-between gap-3">
              <h2 class="text-sm font-semibold">{{ t('app.shell.sync.title') }}</h2>
              <Badge
                :variant="
                  connectionState === 'connected'
                    ? 'secondary'
                    : connectionState === 'disconnected'
                      ? 'destructive'
                      : 'outline'
                "
              >
                {{ t(`app.shell.sync.connection.${connectionState}`) }}
              </Badge>
            </div>

            <div class="text-content-muted flex items-center justify-between gap-3 text-xs">
              <span>{{ t('app.shell.sync.lastSync') }}</span>
              <span :title="syncTimeTitle()">{{ relativeSyncTime }}</span>
            </div>

            <div
              v-if="variant === 'app' && offlineState.displayingStale && offlineState.snapshot"
              role="status"
              class="text-content-muted text-xs"
              data-testid="sync-stale-hint"
            >
              {{
                t('app.shell.sync.stale', {
                  time: new Date(offlineState.snapshot.savedAt).toLocaleString(),
                })
              }}
            </div>

            <div
              v-if="variant === 'app' && syncStatus.connection === 'disconnected'"
              class="border-destructive/30 bg-destructive/5 text-destructive rounded-md border p-2 text-xs"
              role="status"
              data-testid="sync-error"
            >
              <p class="font-medium">{{ t('app.shell.sync.error') }}</p>
              <p class="mt-1 max-h-24 overflow-auto whitespace-pre-wrap break-words">
                {{ syncStatus.lastError || t('app.shell.sync.connectionError') }}
              </p>
              <p v-if="syncStatus.retryAt">
                {{
                  t('app.shell.sync.retryIn', {
                    count: Math.max(0, Math.ceil((syncStatus.retryAt - relativeTimeNow) / 1000)),
                  })
                }}
              </p>
            </div>

            <Separator />

            <div class="flex gap-2">
              <Button class="flex-1" size="sm" @click="refresh">
                <RefreshCw
                  :class="syncStatus.isSyncing && 'animate-spin'"
                  data-icon="inline-start"
                />
                {{
                  syncStatus.isSyncing ? t('app.shell.sync.syncing') : t('app.shell.sync.syncNow')
                }}
              </Button>
            </div>
          </div>
        </PopoverContent>
      </Popover>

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
