<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { CalendarPlus, Moon, SquareCheckBig, Sun, UserPlus } from '@lucide/vue'

import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
  CommandShortcut,
} from '@/components/ui/command'
import { APP_FOOTER_NAV, APP_PRIMARY_NAV, ADMIN_PRIMARY_NAV } from '@/components/shell/nav'
import { modKeyLabel } from '@/composables/useHotkeys'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { Theme } from '@/stores/ui'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const ui = useUiStore()
const auth = useAuthStore()

const isAdminArea = computed(() => route.path.startsWith('/admin'))
const navItems = computed(() =>
  isAdminArea.value ? ADMIN_PRIMARY_NAV : [...APP_PRIMARY_NAV, ...APP_FOOTER_NAV],
)

const commandShortcut = computed(() => `${modKeyLabel()}K`)

function close(): void {
  ui.closeCommandPalette()
}

function go(name: string, query?: Record<string, string>): void {
  close()
  void router.push({ name, query })
}

function setTheme(theme: Theme): void {
  ui.setTheme(theme)
  close()
}
</script>

<template>
  <CommandDialog
    v-model:open="ui.commandPaletteOpen"
    :title="t('app.shell.command.title')"
    :description="t('app.shell.command.description')"
  >
    <CommandInput :placeholder="t('app.shell.command.placeholder')" />
    <CommandList>
      <CommandEmpty>{{ t('app.shell.command.empty') }}</CommandEmpty>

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
        <CommandItem value="new-event" @select="go('app-calendar', { new: '1' })">
          <CalendarPlus class="size-4" />
          {{ t('app.shell.newEvent') }}
        </CommandItem>
        <CommandItem value="new-task" @select="go('app-tasks', { new: '1' })">
          <SquareCheckBig class="size-4" />
          {{ t('app.shell.newTask') }}
        </CommandItem>
        <CommandItem value="new-contact" @select="go('app-contacts', { new: '1' })">
          <UserPlus class="size-4" />
          {{ t('app.shell.newContact') }}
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
  </CommandDialog>
</template>
