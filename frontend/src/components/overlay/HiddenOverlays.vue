<script setup lang="ts">
import { ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { api } from '@/api/client'
import type { components } from '@/api/generated/schema'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

type HiddenItem = components['schemas']['HiddenOverlayOut']
const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
defineProps<{ externalTrigger?: boolean }>()
const open = defineModel<boolean>('open', { default: false })
const loading = ref(false)
const error = ref(false)
const items = ref<HiddenItem[]>([])
const busy = ref<number | null>(null)
async function load(): Promise<void> {
  loading.value = true
  error.value = false
  try {
    items.value = (
      await api.get<components['schemas']['HiddenOverlaysOut']>('/calendars/overlays/hidden', {
        networkOnly: true,
      })
    ).items
  } catch {
    error.value = true
  } finally {
    loading.value = false
  }
}
watch(open, (value) => {
  if (value) void load()
})
async function restore(item: HiddenItem): Promise<void> {
  if (!item.can_restore || !item.component_type) return
  const scopeLabel = t(
    `app.calendar.overlayInfo.${item.scope === 'this_and_future' ? 'thisAndFuture' : item.scope}`,
  )
  if (
    !(await confirm({
      title: t('app.calendar.overlayInfo.confirmTitle'),
      description: t('app.calendar.overlayInfo.confirmHidden', {
        title: item.summary ?? item.uid,
        scope: scopeLabel,
      }),
      confirmLabel: t('app.calendar.overlayInfo.confirmAction'),
    }))
  )
    return
  const kind = item.component_type === 'VTODO' ? 'tasks' : 'events'
  busy.value = item.id
  try {
    const result = await api.post<components['schemas']['OverlayUndoOut']>(
      `/${kind}/overlay/${item.id}/restore`,
    )
    const invalidate = () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: kind === 'events' ? queryKeys.events.all : queryKeys.tasks.all,
        }),
        queryClient.invalidateQueries({ queryKey: queryKeys.time.all }),
      ])
    await Promise.all([invalidate(), load()])
    toasts.undo(t('app.calendar.overlayCleared'), {
      label: t('common.action.undo'),
      onClick: () => {
        void api
          .post(`/${kind}/overlay/undo`, { undo_token: result.undo_token })
          .then(async () => {
            await Promise.all([invalidate(), load()])
            toasts.success(t('app.calendar.overlayInfo.undone'))
          })
          .catch((err: unknown) =>
            toasts.error(err instanceof Error ? err.message : t('common.error.generic')),
          )
      },
    })
  } catch (err) {
    toasts.error(err instanceof Error ? err.message : t('common.error.generic'))
  } finally {
    busy.value = null
  }
}
</script>

<template>
  <Button v-if="!externalTrigger" variant="ghost" size="sm" @click="open = true">{{
    t('app.calendar.overlayInfo.hiddenItems')
  }}</Button>
  <Sheet v-model:open="open">
    <SheetContent class="z-overlay flex flex-col gap-4 overflow-y-auto">
      <SheetHeader
        ><SheetTitle>{{ t('app.calendar.overlayInfo.hiddenItems') }}</SheetTitle></SheetHeader
      >
      <div class="flex shrink-0 flex-col gap-4 px-4">
        <p v-if="loading">{{ t('app.calendar.overlayInfo.loading') }}</p>
        <div v-else-if="error">
          <p role="alert">{{ t('app.calendar.overlayInfo.loadFailed') }}</p>
          <Button variant="outline" @click="load">{{ t('app.calendar.overlayInfo.retry') }}</Button>
        </div>
        <p v-else-if="!items.length">{{ t('app.calendar.overlayInfo.noHidden') }}</p>
        <div
          v-for="item in items"
          :key="item.id"
          class="rounded border border-border-subtle p-3 text-sm"
        >
          <p>{{ item.summary ?? item.uid }}</p>
          <p class="text-content-muted">
            {{ item.collection_name }} ·
            {{
              t(
                `app.calendar.overlayInfo.${item.scope === 'this_and_future' ? 'thisAndFuture' : item.scope}`,
              )
            }}
            <span v-if="item.recurrence_id || item.range_start"
              >· {{ item.recurrence_id ?? item.range_start }}</span
            >
          </p>
          <p v-if="item.resource_id == null" class="text-content-muted">
            {{
              t(
                `app.calendar.overlayInfo.${item.can_restore ? 'sourceMissing' : 'sourceUnrecoverable'}`,
              )
            }}
          </p>
          <Button
            variant="outline"
            size="sm"
            :disabled="busy !== null || !item.can_restore"
            @click="restore(item)"
            >{{ t('app.calendar.overlayInfo.restoreHidden') }}</Button
          >
        </div>
      </div>
    </SheetContent>
  </Sheet>
</template>
