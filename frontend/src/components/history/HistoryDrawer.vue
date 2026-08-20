<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import {
  fetchHistory,
  fetchHistoryVersion,
  restoreHistoryVersion,
  type HistoryKind,
} from '@/api/history'
import { queryKeys } from '@/api/queryKeys'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import { Button } from '@/components/ui/button'
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from '@/components/ui/drawer'
import { ScrollArea } from '@/components/ui/scroll-area'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

const open = defineModel<boolean>('open', { default: false })

const props = defineProps<{
  kind: HistoryKind
  resourceId: string | number
}>()

const emit = defineEmits<{
  restored: []
}>()

const { t, locale } = useI18n()
const toasts = useToast()
const queryClient = useQueryClient()
const selectedVersion = ref<number | null>(null)

const enabled = computed(() => open.value && props.resourceId !== '')

const {
  data: listData,
  isPending: listPending,
  isError: listError,
  error: listErr,
  refetch: refetchList,
} = useQuery({
  queryKey: computed(() => queryKeys.history.resource(props.kind, props.resourceId)),
  queryFn: ({ signal }) => fetchHistory(props.kind, props.resourceId, signal),
  enabled,
})

const versions = computed(() => listData.value?.items ?? [])

const {
  data: detail,
  isPending: detailPending,
} = useQuery({
  queryKey: computed(() => ['history', props.kind, props.resourceId, selectedVersion.value] as const),
  queryFn: ({ signal }) => {
    const version = selectedVersion.value
    if (version === null) throw new Error('missing version')
    return fetchHistoryVersion(props.kind, props.resourceId, version, signal)
  },
  enabled: computed(() => enabled.value && selectedVersion.value !== null),
})

const restoreMutation = useMutation({
  mutationFn: (version: number) => restoreHistoryVersion(props.kind, props.resourceId, version),
  onSuccess: async () => {
    toasts.success(t('history.restored'))
    await queryClient.invalidateQueries({ queryKey: queryKeys.history.all })
    emit('restored')
  },
  onError: (error) => {
    toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
  },
})

const restoring = computed(() => restoreMutation.isPending.value)

watch(open, (value) => {
  if (!value) selectedVersion.value = null
})

watch(versions, (items) => {
  if (selectedVersion.value === null && items[0]) selectedVersion.value = items[0].version
})

function formatTime(iso: string | null): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

async function onRestore(): Promise<void> {
  const version = selectedVersion.value
  if (version === null) return
  const ok = await confirm({
    title: t('history.restoreTitle', { n: version }),
    description: t('history.restoreBody'),
    confirmLabel: t('common.action.restore'),
    destructive: true,
  })
  if (ok) restoreMutation.mutate(version)
}
</script>

<template>
  <Drawer v-model:open="open" direction="right">
    <DrawerContent class="flex h-full max-h-dvh w-full flex-col sm:max-w-lg">
      <DrawerHeader>
        <DrawerTitle>{{ t('history.title') }}</DrawerTitle>
        <DrawerDescription>{{ t('history.description') }}</DrawerDescription>
      </DrawerHeader>

      <div class="grid min-h-0 flex-1 gap-4 px-4 pb-4 md:grid-cols-2">
        <ScrollArea class="min-h-0">
          <ListSkeleton v-if="listPending" :rows="6" />
          <ErrorState
            v-else-if="listError"
            :message="listErr instanceof Error ? listErr.message : t('common.error.generic')"
            @retry="refetchList()"
          />
          <EmptyState
            v-else-if="versions.length === 0"
            :description="t('history.empty')"
            :action-label="t('history.emptyAction')"
            @action="open = false"
          />
          <ol v-else class="flex flex-col">
            <li v-for="item in versions" :key="item.version">
              <button
                type="button"
                class="hover:bg-surface-sunken flex h-10 w-full items-center justify-between px-2 text-left text-sm"
                :class="item.version === selectedVersion && 'bg-surface-sunken text-brand'"
                @click="selectedVersion = item.version"
              >
                <span>{{ t('history.version', { n: item.version }) }}</span>
                <span class="text-content-muted text-xs tabular-nums">{{ formatTime(item.created_at) }}</span>
              </button>
            </li>
          </ol>
        </ScrollArea>

        <div class="flex min-h-0 flex-col gap-3">
          <p v-if="selectedVersion === null" class="text-content-muted text-sm">
            {{ t('history.selectPrompt') }}
          </p>
          <template v-else>
            <div class="flex items-center justify-between gap-2">
              <p class="text-sm font-medium">{{ t('history.version', { n: selectedVersion }) }}</p>
              <Button size="sm" :disabled="restoring" @click="onRestore">
                {{ t('common.action.restore') }}
              </Button>
            </div>
            <ListSkeleton v-if="detailPending" :rows="4" />
            <ul v-else-if="detail?.diff.length" class="space-y-2 text-xs">
              <li
                v-for="hunk in detail.diff"
                :key="hunk.path"
                class="border-border-subtle rounded-md border p-2 font-mono"
              >
                <p class="font-medium">{{ hunk.path }}</p>
                <p class="text-danger">- {{ hunk.old ?? '∅' }}</p>
                <p class="text-success">+ {{ hunk.new ?? '∅' }}</p>
              </li>
            </ul>
            <p v-else class="text-content-muted text-xs">{{ t('history.noDiff') }}</p>
          </template>
        </div>
      </div>
    </DrawerContent>
  </Drawer>
</template>
