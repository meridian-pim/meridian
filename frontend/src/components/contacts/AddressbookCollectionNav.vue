<script setup lang="ts">
import { computed, ref } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import {
  fetchAddressbooks,
  isReadonlyCollection,
  patchAddressbook,
  type Collection,
} from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { clampEventColor, fallbackEventColor } from '@/components/calendar/eventColor'
import CalendarColorPicker from '@/components/calendar/CalendarColorPicker.vue'
import CalendarRenameDialog from '@/components/calendar/CalendarRenameDialog.vue'
import { Checkbox } from '@/components/ui/checkbox'
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuTrigger,
} from '@/components/ui/context-menu'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { useToast } from '@/composables/useToast'
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const filter = useAddressbookFilterStore()
const ui = useUiStore()
const queryClient = useQueryClient()
const toasts = useToast()

const booksQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
})

const items = computed(() => booksQuery.data.value?.items ?? [])
const renaming = ref<Collection | null>(null)
const coloring = ref<Collection | null>(null)
const colorBusy = ref<number | null>(null)

const scheme = computed(() => {
  if (ui.theme === 'dark') return 'dark' as const
  if (ui.theme === 'light') return 'light' as const
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
})

function colorFor(id: number, color: string | null): string {
  if (color) return clampEventColor(color, scheme.value)
  return fallbackEventColor(String(id), scheme.value)
}

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

async function applyColor(item: Collection, color: string | null): Promise<void> {
  if (colorBusy.value != null) return
  colorBusy.value = item.id
  try {
    await patchAddressbook(item.id, { color })
    toasts.success(t('app.calendar.manage.saved'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.collections.addressbook })
    coloring.value = null
  } catch (error) {
    writeError(error)
  } finally {
    colorBusy.value = null
  }
}
</script>

<template>
  <SidebarMenu>
    <SidebarMenuItem v-for="item in items" :key="item.id">
      <ContextMenu>
        <ContextMenuTrigger as-child>
          <div class="w-full">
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
          </div>
        </ContextMenuTrigger>
        <ContextMenuContent>
          <ContextMenuItem
            v-if="!isReadonlyCollection(item)"
            data-testid="collection-rename"
            @select="renaming = item"
          >
            {{ t('app.calendar.manage.rename') }}
          </ContextMenuItem>
          <ContextMenuItem
            v-if="!isReadonlyCollection(item)"
            data-testid="collection-color"
            @select="coloring = item"
          >
            {{ t('app.calendar.manage.color') }}
          </ContextMenuItem>
        </ContextMenuContent>
      </ContextMenu>
    </SidebarMenuItem>
  </SidebarMenu>
  <CalendarRenameDialog v-model="renaming" :show-timezone="false" />
  <Dialog :open="coloring != null" @update:open="(open) => !open && (coloring = null)">
    <DialogContent class="z-overlay sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('app.calendar.manage.color') }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('app.calendar.manage.color') }}</DialogDescription>
      </DialogHeader>
      <CalendarColorPicker
        v-if="coloring"
        :color="coloring.color"
        @select="applyColor(coloring!, $event)"
      />
    </DialogContent>
  </Dialog>
</template>
