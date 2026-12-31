<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { LogOut, Settings, Shield } from '@lucide/vue'

import { Avatar, AvatarFallback } from '@/components/ui/avatar'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import type { AcceptableValue } from 'reka-ui'

const { t } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const ui = useUiStore()

const initials = computed(() => {
  const name = auth.user?.display_name || auth.user?.username || ''
  const parts = name.trim().split(/\s+/)
  const first = parts[0]?.[0] ?? ''
  const second = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : ''
  return (first + second).toUpperCase() || '?'
})

function onThemeChange(value: AcceptableValue): void {
  if (value === 'light' || value === 'dark' || value === 'auto') ui.setTheme(value)
}

async function onLogout(): Promise<void> {
  try {
    await auth.logout()
  } finally {
    await router.replace({ name: 'login' })
  }
}
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <Button variant="ghost" size="icon" class="size-8" :aria-label="t('app.shell.userMenu')">
        <Avatar class="size-7">
          <AvatarFallback class="text-xs">{{ initials }}</AvatarFallback>
        </Avatar>
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="end" class="min-w-48">
      <DropdownMenuLabel class="font-normal">
        <div class="flex flex-col">
          <span class="text-sm font-medium">{{ auth.user?.display_name }}</span>
          <span class="text-content-muted text-xs">{{ auth.user?.username }}</span>
        </div>
      </DropdownMenuLabel>
      <DropdownMenuSeparator />
      <DropdownMenuItem @select="router.push({ name: 'app-settings' })">
        <Settings class="size-4" />
        {{ t('app.nav.settings') }}
      </DropdownMenuItem>
      <DropdownMenuItem v-if="auth.isAdmin" @select="router.push({ name: 'admin-system' })">
        <Shield class="size-4" />
        {{ t('admin.shell.badge') }}
      </DropdownMenuItem>
      <DropdownMenuSeparator />
      <DropdownMenuLabel class="text-content-muted text-xs font-normal">
        {{ t('app.shell.theme') }}
      </DropdownMenuLabel>
      <DropdownMenuRadioGroup :model-value="ui.theme" @update:model-value="onThemeChange">
        <DropdownMenuRadioItem value="auto">{{
          t('app.settings.theme.auto')
        }}</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="light">{{
          t('app.settings.theme.light')
        }}</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="dark">{{
          t('app.settings.theme.dark')
        }}</DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
      <DropdownMenuSeparator />
      <DropdownMenuItem variant="destructive" @select="onLogout">
        <LogOut class="size-4" />
        {{ t('common.action.logout') }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
