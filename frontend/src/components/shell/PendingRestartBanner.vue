<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { ChevronDown } from '@lucide/vue'

import { enqueueAdminRestart, fetchAdminSystem } from '@/api/admin'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const { t } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()

const systemQuery = useQuery({
  queryKey: queryKeys.admin.system,
  queryFn: ({ signal }) => fetchAdminSystem(signal),
})

const keys = computed(() => systemQuery.data.value?.pending_restart ?? [])
const visible = computed(() => keys.value.length > 0)

const restartMutation = useMutation({
  mutationFn: enqueueAdminRestart,
  onSuccess: () => {
    toasts.success(t('admin.pendingRestart.queued'))
    void queryClient.invalidateQueries({ queryKey: queryKeys.admin.system })
  },
  onError: (error) => {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  },
})

async function onRestart(): Promise<void> {
  const ok = await confirm({
    title: t('admin.pendingRestart.confirmTitle'),
    description: t('admin.pendingRestart.confirmBody'),
    confirmLabel: t('common.action.restart'),
    destructive: true,
  })
  if (ok) restartMutation.mutate()
}
</script>

<template>
  <div v-if="visible" class="bg-warning/15 text-content border-border-subtle border-b">
    <Collapsible>
      <div class="flex h-(--toolbar-height) items-center gap-2 px-4">
        <p class="min-w-0 flex-1 truncate text-sm">{{ t('admin.pendingRestart.title') }}</p>
        <CollapsibleTrigger as-child>
          <Button variant="ghost" size="sm" :aria-label="t('admin.pendingRestart.keys')">
            <ChevronDown class="size-4" />
          </Button>
        </CollapsibleTrigger>
        <Button size="sm" variant="outline" @click="onRestart">
          {{ t('common.action.restart') }}
        </Button>
      </div>
      <CollapsibleContent class="border-border-subtle border-t px-4 py-3">
        <p class="text-content-muted mb-2 text-xs">{{ t('admin.pendingRestart.keys') }}</p>
        <ul class="space-y-1 font-mono text-xs">
          <li v-for="key in keys" :key="key">{{ key }}</li>
        </ul>
      </CollapsibleContent>
    </Collapsible>
  </div>
</template>
