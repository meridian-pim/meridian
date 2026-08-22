<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Lock, Settings2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { RouterLink } from 'vue-router'

import { fetchCalendars, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { clampEventColor, fallbackEventColor } from '@/components/calendar/eventColor'
import { Checkbox } from '@/components/ui/checkbox'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const filter = useCalendarFilterStore()
const ui = useUiStore()

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const items = computed(() => calendarsQuery.data.value?.items ?? [])

const scheme = computed(() => {
  if (ui.theme === 'dark') return 'dark' as const
  if (ui.theme === 'light') return 'light' as const
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
})

function colorFor(id: number, color: string | null): string {
  if (color) return clampEventColor(color, scheme.value)
  return fallbackEventColor(String(id), scheme.value)
}
</script>

<template>
  <SidebarMenu>
    <SidebarMenuItem v-for="item in items" :key="item.id">
      <SidebarMenuButton as-child :tooltip="item.name">
        <label class="flex cursor-pointer items-center gap-2">
          <Checkbox
            :model-value="filter.isVisible(item.id)"
            :aria-label="item.name"
            @update:model-value="filter.setVisible(item.id, $event === true)"
          />
          <span
            class="size-2 shrink-0 rounded-full"
            :class="isReadonlyCollection(item) && 'readonly-stripe'"
            :style="{ backgroundColor: colorFor(item.id, item.color) }"
          />
          <span class="min-w-0 flex-1 truncate">{{ item.name }}</span>
          <Lock
            v-if="isReadonlyCollection(item)"
            class="text-readonly size-3 shrink-0"
            :aria-label="t('app.calendar.readonlyLock')"
          />
        </label>
      </SidebarMenuButton>
    </SidebarMenuItem>
    <SidebarMenuItem>
      <SidebarMenuButton as-child :tooltip="t('app.calendar.manage.link')">
        <RouterLink :to="{ name: 'app-calendars' }">
          <Settings2 class="size-4" />
          <span>{{ t('app.calendar.manage.link') }}</span>
        </RouterLink>
      </SidebarMenuButton>
    </SidebarMenuItem>
  </SidebarMenu>
</template>
