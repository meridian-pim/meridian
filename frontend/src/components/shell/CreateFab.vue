<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { CalendarPlus, Plus, SquareCheckBig, UserPlus } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const router = useRouter()
const ui = useUiStore()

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
  <DropdownMenu v-model:open="ui.createMenuOpen">
    <DropdownMenuTrigger as-child>
      <Button
        size="icon"
        class="z-topbar fixed right-4 bottom-[calc(var(--mobile-tabbar-height)+var(--safe-bottom)+1rem)] size-12 rounded-full shadow-overlay md:hidden"
        :aria-label="t('app.shell.new')"
      >
        <Plus class="size-6" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent side="top" align="end">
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
</template>
