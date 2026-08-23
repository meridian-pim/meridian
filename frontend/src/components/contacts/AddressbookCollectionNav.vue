<script setup lang="ts">
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { fetchAddressbooks, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { clampEventColor, fallbackEventColor } from '@/components/calendar/eventColor'
import { Checkbox } from '@/components/ui/checkbox'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const filter = useAddressbookFilterStore()
const ui = useUiStore()

const booksQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
})

const items = computed(() => booksQuery.data.value?.items ?? [])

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
            :aria-label="t('app.contacts.readonly')"
          />
        </label>
      </SidebarMenuButton>
    </SidebarMenuItem>
  </SidebarMenu>
</template>
