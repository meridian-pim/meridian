<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useDebounceFn } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter, type RouteLocationRaw } from 'vue-router'
import {
  CalendarDays,
  CalendarPlus,
  ListTodo,
  Moon,
  Search,
  SquareCheckBig,
  Sun,
  Timer,
  UserPlus,
  Users,
} from '@lucide/vue'

import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { fetchSearch, type SearchHitOut, type SearchKind } from '@/api/search'
import { hitTo } from '@/components/search/hitTo'
import { goNewItem, startUnlinkedTimer, type CreateKind } from '@/components/shell/createNav'
import { APP_FOOTER_NAV, APP_PRIMARY_NAV, ADMIN_PRIMARY_NAV } from '@/components/shell/nav'
import {
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
  useCommand,
} from '@/components/ui/command'
import { Spinner } from '@/components/ui/spinner'
import { modKeyLabel } from '@/composables/useHotkeys'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const SEARCH_DEBOUNCE_MS = 300
const SEARCH_LIMIT = 12

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const ui = useUiStore()
const auth = useAuthStore()
const toasts = useToast()
const queryClient = useQueryClient()
const { filterState } = useCommand()

const isAdminArea = computed(() => route.path.startsWith('/admin'))
const navItems = computed(() =>
  isAdminArea.value ? ADMIN_PRIMARY_NAV : [...APP_PRIMARY_NAV, ...APP_FOOTER_NAV],
)

const commandShortcut = computed(() => `${modKeyLabel()}K`)
const search = computed(() => filterState.search.trim())
const hasQuery = computed(() => search.value.length > 0)
const contentSearchEnabled = computed(() => hasQuery.value && !isAdminArea.value)

const debouncedSearch = ref('')
const applySearch = useDebounceFn((value: string) => {
  debouncedSearch.value = value
}, SEARCH_DEBOUNCE_MS)

watch(
  search,
  (value) => {
    if (!value) {
      applySearch.cancel()
      debouncedSearch.value = ''
      return
    }
    applySearch(value)
  },
  { immediate: true },
)

onUnmounted(() => {
  applySearch.cancel()
})

function syncPaletteSearch(open: boolean): void {
  if (!open) {
    applySearch.cancel()
    filterState.search = ''
    debouncedSearch.value = ''
    return
  }
  if (ui.commandQuery !== filterState.search) filterState.search = ui.commandQuery
}

watch([() => ui.commandPaletteOpen, () => ui.commandQuery], ([open]) => syncPaletteSearch(open))
watch(
  () => filterState.search,
  (value) => {
    if (!ui.commandPaletteOpen || value === ui.commandQuery) return
    ui.commandQuery = value
  },
)
onMounted(() => syncPaletteSearch(ui.commandPaletteOpen))

const paletteQuery = useQuery({
  queryKey: computed(() => queryKeys.search.palette(debouncedSearch.value)),
  queryFn: ({ signal }) => fetchSearch({ q: debouncedSearch.value, limit: SEARCH_LIMIT }, signal),
  enabled: computed(() => !isAdminArea.value && debouncedSearch.value.length > 0),
})

const events = computed(() => paletteQuery.data.value?.events ?? [])
const tasks = computed(() => paletteQuery.data.value?.tasks ?? [])
const contacts = computed(() => paletteQuery.data.value?.contacts ?? [])
const hasHits = computed(() => events.value.length + tasks.value.length + contacts.value.length > 0)
const pending = computed(
  () => contentSearchEnabled.value && paletteQuery.isPending.value && !paletteQuery.data.value,
)
const errorMessage = computed(() => {
  if (!contentSearchEnabled.value || !paletteQuery.isError.value) return null
  const err = paletteQuery.error.value
  return isApiError(err) ? err.message : t('common.error.generic')
})
const showEmpty = computed(
  () => contentSearchEnabled.value && !pending.value && !errorMessage.value && !hasHits.value,
)

const groupMeta: { key: SearchKind; hits: () => SearchHitOut[]; headingKey: string }[] = [
  { key: 'event', hits: () => events.value, headingKey: 'app.search.group.events' },
  { key: 'task', hits: () => tasks.value, headingKey: 'app.search.group.tasks' },
  { key: 'contact', hits: () => contacts.value, headingKey: 'app.search.group.contacts' },
]

const resultGroups = computed(() =>
  groupMeta
    .map((group) => ({ key: group.key, headingKey: group.headingKey, hits: group.hits() }))
    .filter((group) => group.hits.length > 0),
)

const kindIcon = {
  event: CalendarDays,
  task: ListTodo,
  contact: Users,
} as const

function titleOf(hit: SearchHitOut): string {
  const summary = hit.summary?.trim()
  return summary && summary.length > 0 ? summary : t('app.search.untitled')
}

function hitKey(hit: SearchHitOut): string {
  return `${hit.kind}:${hit.id}:${hit.instance_start ?? ''}`
}

function closeAndPush(to: RouteLocationRaw): void {
  ui.closeCommandPalette()
  void router.push(to)
}

function go(name: string): void {
  closeAndPush({ name })
}

function goNew(kind: CreateKind): void {
  ui.closeCommandPalette()
  void goNewItem(router, route, kind)
}

async function startTimer(): Promise<void> {
  ui.closeCommandPalette()
  try {
    await startUnlinkedTimer()
    toasts.success(t('app.time.started'))
    void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
  } catch (error) {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  }
}

function openHit(hit: SearchHitOut): void {
  closeAndPush(hitTo(hit, auth.user?.default_tzid ?? 'UTC'))
}

function openAllResults(): void {
  closeAndPush({ name: 'app-search', query: { q: search.value } })
}

function setTheme(theme: Theme): void {
  ui.setTheme(theme)
  ui.closeCommandPalette()
}
</script>

<template>
  <CommandInput :placeholder="t('app.shell.command.placeholder')" />
  <CommandList :aria-busy="pending || undefined">
    <CommandEmpty v-if="!contentSearchEnabled">{{ t('app.shell.command.empty') }}</CommandEmpty>

    <template v-if="contentSearchEnabled">
      <div v-if="pending" class="text-content-muted flex items-center gap-2 px-2 py-2 text-sm">
        <Spinner class="size-4" />
        {{ t('common.loading') }}
      </div>
      <p v-else-if="errorMessage" class="text-danger px-2 py-2 text-sm" role="alert">
        {{ errorMessage }}
      </p>
      <p v-else-if="showEmpty" class="text-content-muted px-2 py-2 text-sm" role="status">
        {{ t('common.empty.searchQuery', { query: search }) }}
      </p>

      <CommandGroup v-for="group in resultGroups" :key="group.key" :heading="t(group.headingKey)">
        <CommandItem
          v-for="hit in group.hits"
          :key="hitKey(hit)"
          :value="`${search} ${hitKey(hit)} ${titleOf(hit)}`"
          :data-kind="hit.kind"
          @select="openHit(hit)"
        >
          <span class="hidden" aria-hidden="true">{{ search }}</span>
          <component :is="kindIcon[hit.kind]" class="size-4" />
          <span class="min-w-0 flex-1 truncate">{{ titleOf(hit) }}</span>
        </CommandItem>
      </CommandGroup>

      <CommandGroup>
        <CommandItem :value="`${search} view-all-results`" @select="openAllResults">
          <span class="hidden" aria-hidden="true">{{ search }}</span>
          <Search class="size-4" />
          {{ t('app.shell.command.viewAllResults') }}
        </CommandItem>
      </CommandGroup>

      <CommandSeparator />
    </template>

    <CommandGroup :heading="t('app.shell.command.navigation')">
      <CommandItem
        v-for="item in navItems"
        :key="item.name"
        :value="item.name"
        @select="go(item.name)"
      >
        <component :is="item.icon" class="size-4" />
        {{ t(item.titleKey) }}
      </CommandItem>
      <CommandItem
        v-if="auth.isAdmin && !isAdminArea"
        value="admin-system"
        @select="go('admin-system')"
      >
        {{ t('admin.shell.badge') }}
      </CommandItem>
    </CommandGroup>

    <CommandSeparator />

    <CommandGroup :heading="t('app.shell.command.actions')">
      <CommandItem value="new-event" @select="goNew('event')">
        <CalendarPlus class="size-4" />
        {{ t('app.shell.newEvent') }}
      </CommandItem>
      <CommandItem value="new-task" @select="goNew('task')">
        <SquareCheckBig class="size-4" />
        {{ t('app.shell.newTask') }}
      </CommandItem>
      <CommandItem value="new-contact" @select="goNew('contact')">
        <UserPlus class="size-4" />
        {{ t('app.shell.newContact') }}
      </CommandItem>
      <CommandItem value="new-timer" @select="startTimer">
        <Timer class="size-4" />
        {{ t('app.shell.newTimer') }}
      </CommandItem>
    </CommandGroup>

    <CommandSeparator />

    <CommandGroup :heading="t('app.shell.command.theme')">
      <CommandItem value="theme-auto" @select="setTheme('auto')">
        {{ t('app.settings.theme.auto') }}
      </CommandItem>
      <CommandItem value="theme-light" @select="setTheme('light')">
        <Sun class="size-4" />
        {{ t('app.settings.theme.light') }}
      </CommandItem>
      <CommandItem value="theme-dark" @select="setTheme('dark')">
        <Moon class="size-4" />
        {{ t('app.settings.theme.dark') }}
      </CommandItem>
    </CommandGroup>
  </CommandList>
  <p class="text-content-muted px-3 pb-2 text-xs">
    <CommandShortcut>{{ commandShortcut }}</CommandShortcut>
  </p>
</template>
