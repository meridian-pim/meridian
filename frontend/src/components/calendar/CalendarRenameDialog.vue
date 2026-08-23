<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { patchAddressbook, patchCalendar, type Collection } from '@/api/collections'
import { queryKeys } from '@/api/queryKeys'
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
import { useToast } from '@/composables/useToast'

const item = defineModel<Collection | null>({ default: null })
withDefaults(defineProps<{ showTimezone?: boolean }>(), { showTimezone: true })
const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()

const editName = ref('')
const editTimezone = ref('')

watch(
  item,
  (row) => {
    if (!row) return
    editName.value = row.name
    editTimezone.value = row.calendar_timezone ?? ''
  },
  { immediate: true },
)

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

const saveMutation = useMutation({
  mutationFn: () => {
    const row = item.value
    if (!row) throw new Error('missing')
    const name = editName.value.trim()
    if (!name) throw new ApiError(400, 'invalid', t('app.calendar.manage.nameRequired'))
    if (row.type === 'addressbook') return patchAddressbook(row.id, { name })
    return patchCalendar(row.id, {
      name,
      calendar_timezone: editTimezone.value.trim() || null,
    })
  },
  onSuccess: () => {
    const key =
      item.value?.type === 'addressbook'
        ? queryKeys.collections.addressbook
        : queryKeys.collections.calendar
    item.value = null
    toasts.success(t('app.calendar.manage.saved'))
    void queryClient.invalidateQueries({ queryKey: key })
  },
  onError: writeError,
})

const saving = computed(() => saveMutation.isPending.value)
</script>

<template>
  <Dialog :open="item != null" @update:open="(open) => !open && (item = null)">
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
        <div v-if="showTimezone" class="flex flex-col gap-1">
          <Label for="calendar-edit-tz">{{ t('app.calendar.manage.timezone') }}</Label>
          <Input
            id="calendar-edit-tz"
            v-model="editTimezone"
            :placeholder="t('app.calendar.manage.timezonePlaceholder')"
            autocomplete="off"
          />
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" @click="item = null">
            {{ t('common.action.cancel') }}
          </Button>
          <Button type="submit" :disabled="!editName.trim() || saving">
            {{ t('common.action.save') }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
