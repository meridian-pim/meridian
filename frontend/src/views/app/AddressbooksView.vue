<script setup lang="ts">
import { computed, ref } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { Lock, Users } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import {
  createAddressbook,
  deleteAddressbook,
  fetchAddressbooks,
  isReadonlyCollection,
  patchAddressbook,
  type Collection,
} from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
import CalendarColorPicker from '@/components/calendar/CalendarColorPicker.vue'
import CalendarRenameDialog from '@/components/calendar/CalendarRenameDialog.vue'
import { canRename, sourceLabel } from '@/components/calendar/calendarManage'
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
import { useAddressbookFilterStore } from '@/stores/addressbookFilter'

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const filter = useAddressbookFilterStore()

const listQuery = useQuery({
  queryKey: queryKeys.collections.addressbook,
  queryFn: ({ signal }) => fetchAddressbooks(signal),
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
const colorBusy = ref<number | null>(null)

function canDelete(item: Collection): boolean {
  if (item.source_type === 'local' || item.source_type === 'external') return true
  return item.source_type === 'generated'
}

function invalidate(): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: queryKeys.collections.addressbook })
}

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

const createMutation = useMutation({
  mutationFn: () => createAddressbook({ name: createName.value.trim() }),
  onSuccess: (row) => {
    filter.setVisible(row.id, true)
    createOpen.value = false
    createName.value = ''
    toasts.success(t('app.contacts.manage.created'))
    void invalidate()
  },
  onError: writeError,
})

const creating = computed(() => createMutation.isPending.value)

function submitCreate(): void {
  if (!createName.value.trim() || creating.value) return
  createMutation.mutate()
}

async function applyColor(item: Collection, color: string | null): Promise<void> {
  colorBusy.value = item.id
  try {
    await patchAddressbook(item.id, { color })
    toasts.success(t('app.contacts.manage.saved'))
    await invalidate()
  } catch (error) {
    writeError(error)
  } finally {
    colorBusy.value = null
  }
}

async function onDelete(item: Collection): Promise<void> {
  const external = item.source_type === 'external'
  const generated = item.source_type === 'generated'
  const titleKey = external
    ? 'app.contacts.manage.unsubscribeTitle'
    : 'app.contacts.manage.deleteTitle'
  const bodyKey = external
    ? 'app.contacts.manage.unsubscribeBody'
    : generated
      ? 'app.contacts.manage.deleteGeneratedBody'
      : 'app.contacts.manage.deleteBody'
  const labelKey = external ? 'app.contacts.manage.unsubscribe' : 'app.contacts.manage.delete'
  const ok = await confirm({
    title: t(titleKey, { name: item.name }),
    description: t(bodyKey),
    confirmLabel: t(labelKey),
    destructive: true,
  })
  if (!ok) return
  try {
    if (generated) await deleteAddressbook(item.id, { force: true })
    else await deleteAddressbook(item.id)
    toasts.success(t('app.contacts.manage.deleted'))
    await invalidate()
  } catch (error) {
    writeError(error)
  }
}
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <div class="flex items-center justify-between gap-3">
      <h1 class="text-content text-xl font-semibold">{{ t('app.contacts.manage.title') }}</h1>
      <Button type="button" size="sm" @click="createOpen = true">
        {{ t('app.contacts.manage.create') }}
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
      :description="t('app.contacts.manage.empty')"
      :action-label="t('app.contacts.manage.create')"
      :icon="Users"
      @action="createOpen = true"
    />
    <ul v-else class="divide-border-subtle border-border-subtle divide-y rounded-md border">
      <li
        v-for="item in items"
        :key="item.id"
        class="flex min-h-10 items-center gap-3 px-3 py-2"
        data-testid="addressbook-row"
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
              data-testid="addressbook-color"
            />
          </PopoverTrigger>
          <PopoverContent class="w-56 p-3" align="start">
            <CalendarColorPicker :color="item.color" @select="applyColor(item, $event)" />
          </PopoverContent>
        </Popover>

        <div class="min-w-0 flex-1">
          <p class="text-content flex items-center gap-1.5 truncate text-sm">
            <span class="truncate">{{ item.name }}</span>
            <Lock
              v-if="isReadonlyCollection(item)"
              class="text-readonly size-3 shrink-0"
              :aria-label="t('app.contacts.readonly')"
            />
          </p>
          <p class="text-content-muted text-xs tabular-nums">
            {{ t(sourceLabel(item)) }} ·
            {{ t('app.contacts.manage.count', { n: item.resource_count }) }}
          </p>
        </div>

        <Button
          v-if="canRename(item)"
          type="button"
          variant="outline"
          size="sm"
          data-testid="addressbook-rename"
          @click="editing = item"
        >
          {{ t('app.contacts.manage.rename') }}
        </Button>
        <Button
          v-if="canDelete(item)"
          type="button"
          variant="outline"
          size="sm"
          data-testid="addressbook-delete"
          @click="onDelete(item)"
        >
          {{
            item.source_type === 'external'
              ? t('app.contacts.manage.unsubscribe')
              : t('app.contacts.manage.delete')
          }}
        </Button>
      </li>
    </ul>

    <Dialog v-model:open="createOpen">
      <DialogContent class="z-overlay sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{{ t('app.contacts.manage.create') }}</DialogTitle>
          <DialogDescription class="sr-only">{{ t('app.contacts.manage.name') }}</DialogDescription>
        </DialogHeader>
        <form class="flex flex-col gap-3" @submit.prevent="submitCreate">
          <div class="flex flex-col gap-1">
            <Label for="addressbook-create-name">{{ t('app.contacts.manage.name') }}</Label>
            <Input id="addressbook-create-name" v-model="createName" autocomplete="off" />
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

    <CalendarRenameDialog v-model="editing" :show-timezone="false" />
  </section>
</template>
