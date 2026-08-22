<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Lock, Plus } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { createCalendar, fetchCalendars, isReadonlyCollection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import { clampEventColor, fallbackEventColor } from '@/components/calendar/eventColor'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { SidebarMenu, SidebarMenuButton, SidebarMenuItem } from '@/components/ui/sidebar'
import { useToast } from '@/composables/useToast'
import { useCalendarFilterStore } from '@/stores/calendarFilter'
import { useUiStore } from '@/stores/ui'

const { t } = useI18n()
const filter = useCalendarFilterStore()
const ui = useUiStore()
const toasts = useToast()
const queryClient = useQueryClient()
const createOpen = ref(false)
const newName = ref('')

const calendarsQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const items = computed(() => calendarsQuery.data.value?.items ?? [])
const canSubmit = computed(() => newName.value.trim().length > 0)

const scheme = computed(() => {
  if (ui.theme === 'dark') return 'dark' as const
  if (ui.theme === 'light') return 'light' as const
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
})

function colorFor(id: number, color: string | null): string {
  if (color) return clampEventColor(color, scheme.value)
  return fallbackEventColor(String(id), scheme.value)
}

function openCreate(): void {
  newName.value = ''
  createOpen.value = true
}

const createMutation = useMutation({
  mutationFn: () => createCalendar({ name: newName.value.trim() }),
  onSuccess: (row) => {
    toasts.success(t('app.calendar.newCalendarCreated'))
    filter.setVisible(row.id, true)
    createOpen.value = false
    newName.value = ''
    void queryClient.invalidateQueries({ queryKey: queryKeys.collections.calendar })
  },
  onError: (error) => {
    toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
  },
})

function submitCreate(): void {
  if (!canSubmit.value || createMutation.isPending.value) return
  createMutation.mutate()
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
      <SidebarMenuButton :tooltip="t('app.calendar.newCalendar')" @click="openCreate">
        <Plus class="size-4" />
        <span>{{ t('app.calendar.newCalendar') }}</span>
      </SidebarMenuButton>
    </SidebarMenuItem>
  </SidebarMenu>
  <Dialog v-model:open="createOpen">
    <DialogContent class="z-overlay sm:max-w-sm">
      <DialogHeader>
        <DialogTitle>{{ t('app.calendar.newCalendar') }}</DialogTitle>
        <DialogDescription>{{ t('app.calendar.newCalendarName') }}</DialogDescription>
      </DialogHeader>
      <form class="flex flex-col gap-3" @submit.prevent="submitCreate">
        <div class="flex flex-col gap-1">
          <Label for="new-calendar-name">{{ t('app.calendar.newCalendarName') }}</Label>
          <Input id="new-calendar-name" v-model="newName" autocomplete="off" />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="createOpen = false">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="submit" :disabled="!canSubmit || createMutation.isPending">
            {{ t('common.action.create') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
