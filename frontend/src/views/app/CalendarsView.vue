<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CalendarRange, Lock } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import {
  createCalendar,
  deleteCalendar,
  fetchCalendars,
  isReadonlyCollection,
  patchCalendar,
  type Collection,
} from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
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
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { isTagHexColor } from '@/lib/tags'
import { useCalendarFilterStore } from '@/stores/calendarFilter'

const PRESETS = [
  '#e11d48',
  '#f97316',
  '#eab308',
  '#22c55e',
  '#0d9488',
  '#2563eb',
  '#7c3aed',
  '#db2777',
]

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const filter = useCalendarFilterStore()

const listQuery = useQuery({
  queryKey: queryKeys.collections.calendar,
  queryFn: ({ signal }) => fetchCalendars(signal),
})

const items = computed(() => listQuery.data.value?.items ?? [])
const errorMessage = computed(() => {
  if (!listQuery.isError.value) return null
  const err = listQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})
const pending = computed(() => listQuery.isPending.value && items.value.length === 0)

const createOpen = ref(false)
const createName = ref('')
const editing = ref<Collection | null>(null)
const editName = ref('')
const editTimezone = ref('')
const colorBusy = ref<number | null>(null)

function sourceLabel(item: Collection): string {
  if (item.source_type === 'external') return t('app.calendar.manage.sourceExternal')
  if (item.source_type === 'generated') return t('app.calendar.manage.sourceGenerated')
  return t('app.calendar.manage.sourceLocal')
}

function canRename(item: Collection): boolean {
  return item.source_type === 'local' && item.writable
}

function canDelete(item: Collection): boolean {
  return item.source_type === 'local' || item.source_type === 'external'
}

function invalidate(): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: queryKeys.collections.calendar })
}

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

const createMutation = useMutation({
  mutationFn: () => createCalendar({ name: createName.value.trim() }),
  onSuccess: (row) => {
    filter.setVisible(row.id, true)
    createOpen.value = false
    createName.value = ''
    toasts.success(t('app.calendar.manage.created'))
    void invalidate()
  },
  onError: writeError,
})

const creating = computed(() => createMutation.isPending.value)

function submitCreate(): void {
  if (!createName.value.trim() || creating.value) return
  createMutation.mutate()
}

function openEdit(item: Collection): void {
  editing.value = item
  editName.value = item.name
  editTimezone.value = item.calendar_timezone ?? ''
}

const saveMutation = useMutation({
  mutationFn: () => {
    const row = editing.value
    if (!row) throw new Error('missing')
    const name = editName.value.trim()
    if (!name) throw new ApiError(400, 'invalid', t('app.calendar.manage.nameRequired'))
    return patchCalendar(row.id, {
      name,
      calendar_timezone: editTimezone.value.trim() || null,
    })
  },
  onSuccess: () => {
    editing.value = null
    toasts.success(t('app.calendar.manage.saved'))
    void invalidate()
  },
  onError: writeError,
})

const saving = computed(() => saveMutation.isPending.value)

async function applyColor(item: Collection, color: string | null): Promise<void> {
  colorBusy.value = item.id
  try {
    await patchCalendar(item.id, { color })
    toasts.success(t('app.calendar.manage.saved'))
    await invalidate()
  } catch (error) {
    writeError(error)
  } finally {
    colorBusy.value = null
  }
}

function applyHex(item: Collection, raw: string): void {
  const value = raw.trim()
  if (value === '') {
    void applyColor(item, null)
    return
  }
  if (isTagHexColor(value)) void applyColor(item, value)
}

async function onDelete(item: Collection): Promise<void> {
  const external = item.source_type === 'external'
  const ok = await confirm({
    title: t(external ? 'app.calendar.manage.unsubscribeTitle' : 'app.calendar.manage.deleteTitle', {
      name: item.name,
    }),
    description: t(external ? 'app.calendar.manage.unsubscribeBody' : 'app.calendar.manage.deleteBody'),
    confirmLabel: t(external ? 'app.calendar.manage.unsubscribe' : 'app.calendar.manage.delete'),
    destructive: true,
  })
  if (!ok) return
  try {
    await deleteCalendar(item.id)
    toasts.success(t('app.calendar.manage.deleted'))
    await invalidate()
  } catch (error) {
    writeError(error)
  }
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <div class="flex items-center justify-between gap-3">
      <h1 class="text-content text-xl font-semibold">{{ t('app.calendar.manage.title') }}</h1>
      <Button type="button" size="sm" @click="createOpen = true">
        {{ t('app.calendar.manage.create') }}
      </Button>
    </div>

    <ListSkeleton v-if="pending" />
    <ErrorState
      v-else-if="errorMessage && items.length === 0"
      :message="errorMessage"
      @retry="listQuery.refetch()"
    />
    <EmptyState
      v-else-if="items.length === 0"
      :description="t('app.calendar.manage.empty')"
      :action-label="t('app.calendar.manage.create')"
      :icon="CalendarRange"
      @action="createOpen = true"
    />
    <ul v-else class="divide-border-subtle border-border-subtle divide-y rounded-md border">
      <li
        v-for="item in items"
        :key="item.id"
        class="flex min-h-10 items-center gap-3 px-3 py-2"
        data-testid="calendar-row"
        :data-id="item.id"
      >
        <Popover>
          <PopoverTrigger as-child>
            <button
              type="button"
              class="border-border-subtle size-6 shrink-0 rounded-sm border"
              :style="item.color ? { backgroundColor: item.color } : undefined"
              :class="!item.color && 'bg-surface-sunken'"
              :aria-label="item.name"
              :disabled="colorBusy === item.id"
              data-testid="calendar-color"
            />
          </PopoverTrigger>
          <PopoverContent class="w-56 p-3" align="start">
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="preset in PRESETS"
                :key="preset"
                type="button"
                class="border-border-subtle size-6 rounded-sm border"
                :style="{ backgroundColor: preset }"
                :aria-label="preset"
                data-testid="calendar-color-preset"
                @click="applyColor(item, preset)"
              />
            </div>
            <Input
              class="mt-3 h-8 font-mono text-xs"
              :model-value="item.color ?? ''"
              placeholder="#RRGGBB"
              @change="
                applyHex(item, ($event.target as HTMLInputElement | null)?.value ?? '')
              "
            />
          </PopoverContent>
        </Popover>

        <div class="min-w-0 flex-1">
          <p class="text-content flex items-center gap-1.5 truncate text-sm">
            <span class="truncate">{{ item.name }}</span>
            <Lock
              v-if="isReadonlyCollection(item)"
              class="text-readonly size-3 shrink-0"
              :aria-label="t('app.calendar.readonlyLock')"
            />
          </p>
          <p class="text-content-muted text-xs tabular-nums">
            {{ sourceLabel(item) }} · {{ t('app.calendar.manage.count', { n: item.resource_count }) }}
          </p>
        </div>

        <Button
          v-if="canRename(item)"
          type="button"
          variant="outline"
          size="sm"
          data-testid="calendar-rename"
          @click="openEdit(item)"
        >
          {{ t('app.calendar.manage.rename') }}
        </Button>
        <Button
          v-if="canDelete(item)"
          type="button"
          variant="outline"
          size="sm"
          data-testid="calendar-delete"
          @click="onDelete(item)"
        >
          {{
            item.source_type === 'external'
              ? t('app.calendar.manage.unsubscribe')
              : t('app.calendar.manage.delete')
          }}
        </Button>
      </li>
    </ul>

    <Dialog v-model:open="createOpen">
      <DialogContent class="z-overlay sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{{ t('app.calendar.manage.create') }}</DialogTitle>
          <DialogDescription class="sr-only">{{ t('app.calendar.manage.name') }}</DialogDescription>
        </DialogHeader>
        <form class="flex flex-col gap-3" @submit.prevent="submitCreate">
          <div class="flex flex-col gap-1">
            <Label for="calendar-create-name">{{ t('app.calendar.manage.name') }}</Label>
            <Input id="calendar-create-name" v-model="createName" autocomplete="off" />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" @click="createOpen = false">
              {{ t('common.action.cancel') }}
            </Button>
            <Button type="submit" :disabled="!createName.trim() || creating">
              {{ t('common.action.create') }}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>

    <Dialog :open="editing != null" @update:open="(open) => !open && (editing = null)">
      <DialogContent class="z-overlay sm:max-w-sm" data-testid="calendar-rename-dialog">
        <DialogHeader>
          <DialogTitle>{{ t('app.calendar.manage.rename') }}</DialogTitle>
          <DialogDescription class="sr-only">{{ t('app.calendar.manage.name') }}</DialogDescription>
        </DialogHeader>
        <form class="flex flex-col gap-3" @submit.prevent="saveMutation.mutate()">
          <div class="flex flex-col gap-1">
            <Label for="calendar-edit-name">{{ t('app.calendar.manage.name') }}</Label>
            <Input id="calendar-edit-name" v-model="editName" autocomplete="off" />
          </div>
          <div class="flex flex-col gap-1">
            <Label for="calendar-edit-tz">{{ t('app.calendar.manage.timezone') }}</Label>
            <Input
              id="calendar-edit-tz"
              v-model="editTimezone"
              :placeholder="t('app.calendar.manage.timezonePlaceholder')"
              autocomplete="off"
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" @click="editing = null">
              {{ t('common.action.cancel') }}
            </Button>
            <Button type="submit" :disabled="!editName.trim() || saving">
              {{ t('common.action.save') }}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  </section>
</template>
