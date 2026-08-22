<script setup lang="ts">
import { computed } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { useRoute, useRouter } from 'vue-router'
import { useMediaQuery } from '@vueuse/core'
import { CalendarPlus, SquareCheckBig, Timer, UserPlus } from '@lucide/vue'

import { isApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import { goNewItem, startUnlinkedTimer, type CreateKind } from '@/components/shell/createNav'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useToast } from '@/composables/useToast'
import { useUiStore } from '@/stores/ui'

const props = defineProps<{
  /** 桌面顶栏 / 手机 FAB。同一时刻只挂一份，避免两个触发器抢同一个 open。 */
  surface: 'desktop' | 'mobile'
}>()

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const ui = useUiStore()
const toasts = useToast()
const queryClient = useQueryClient()
const isDesktop = useMediaQuery('(min-width: 768px)')
const active = computed(() => (props.surface === 'desktop' ? isDesktop.value : !isDesktop.value))

function onSelect(kind: CreateKind): void {
  void goNewItem(router, route, kind)
}

async function onStartTimer(): Promise<void> {
  try {
    await startUnlinkedTimer()
    toasts.success(t('app.time.started'))
    void queryClient.invalidateQueries({ queryKey: queryKeys.time.all })
  } catch (error) {
    toasts.error(isApiError(error) ? error.message : t('common.error.generic'))
  }
}
</script>

<template>
  <DropdownMenu v-if="active" v-model:open="ui.createMenuOpen">
    <DropdownMenuTrigger as-child>
      <slot />
    </DropdownMenuTrigger>
    <DropdownMenuContent :side="surface === 'mobile' ? 'top' : 'bottom'" align="end">
      <DropdownMenuItem @select="onSelect('event')">
        <CalendarPlus class="size-4" />
        {{ t('app.shell.newEvent') }}
      </DropdownMenuItem>
      <DropdownMenuItem @select="onSelect('task')">
        <SquareCheckBig class="size-4" />
        {{ t('app.shell.newTask') }}
      </DropdownMenuItem>
      <DropdownMenuItem @select="onSelect('contact')">
        <UserPlus class="size-4" />
        {{ t('app.shell.newContact') }}
      </DropdownMenuItem>
      <DropdownMenuItem @select="onStartTimer">
        <Timer class="size-4" />
        {{ t('app.shell.newTimer') }}
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
