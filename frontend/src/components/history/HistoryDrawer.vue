<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import {
  fetchHistory,
  fetchHistoryVersion,
  restoreHistoryVersion,
  type HistoryKind,
  type HistoryVersionDetail,
} from '@/api/history'
import { queryKeys } from '@/api/queryKeys'
import EmptyState from '@/components/common/EmptyState.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import ListSkeleton from '@/components/common/ListSkeleton.vue'
import {
  changedLines,
  latestVersion,
  lineDiff,
  previousVersion,
  rawPair,
  visibleChangedLines,
} from '@/components/history/diff'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { ScrollArea } from '@/components/ui/scroll-area'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { cn } from '@/lib/utils'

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
const versionsNewestFirst = computed(() => [...versions.value].reverse())

const {
  data: detail,
  isPending: detailPending,
  isError: detailError,
  error: detailErr,
  refetch: refetchDetail,
} = useQuery({
  queryKey: computed(
    () => ['history', props.kind, props.resourceId, selectedVersion.value] as const,
  ),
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
const selectedIsFirst = computed(() => {
  if (selectedVersion.value === null) return false
  return previousVersion(versions.value, selectedVersion.value) === undefined
})

const structuredHunks = computed(() => detail.value?.diff ?? [])

const rawChanges = computed(() => {
  if (selectedVersion.value === null) return []
  const pair = rawPair(versions.value, selectedVersion.value)
  if (!pair) return []
  return changedLines(lineDiff(pair.oldRaw, pair.newRaw))
})
const visibleRawChanges = computed(() => visibleChangedLines(rawChanges.value))

const parsedLabel = computed(() => parsedHeadline(detail.value ?? null))

function selectLatest(items: typeof versions.value): void {
  const latest = latestVersion(items)
  if (latest) selectedVersion.value = latest.version
}

watch(open, (value) => {
  if (!value) {
    selectedVersion.value = null
    return
  }
  if (versions.value.length) selectLatest(versions.value)
})

watch(versions, (items) => {
  if (!open.value) return
  if (selectedVersion.value === null) selectLatest(items)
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

function parsedHeadline(row: HistoryVersionDetail | null): string | null {
  const parsed = row?.parsed
  if (!parsed) return null
  if ('summary' in parsed && typeof parsed.summary === 'string') return parsed.summary
  if ('fn' in parsed && typeof parsed.fn === 'string') return parsed.fn
  return null
}

function displayValue(value: string | null | undefined): string {
  return value == null || value === '' ? t('history.emptyValue') : value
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
  <Dialog v-model:open="open">
    <DialogContent
      class="z-overlay flex h-[min(42rem,90dvh)] w-full flex-col overflow-hidden sm:max-w-5xl"
      data-testid="history-dialog"
    >
      <DialogHeader class="shrink-0">
        <DialogTitle>{{ t('history.title') }}</DialogTitle>
        <DialogDescription>{{ t('history.description') }}</DialogDescription>
      </DialogHeader>

      <div
        class="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-hidden md:grid-cols-[16rem_minmax(0,1fr)]"
      >
        <ScrollArea class="h-full min-h-0 rounded-md border">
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
          <ol v-else class="flex flex-col p-1">
            <li v-for="item in versionsNewestFirst" :key="item.version">
              <button
                type="button"
                :class="
                  cn(
                    'hover:bg-surface-sunken flex min-h-10 w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm',
                    item.version === selectedVersion && 'bg-surface-sunken text-brand',
                  )
                "
                @click="selectedVersion = item.version"
              >
                <span>{{ t('history.version', { n: item.version }) }}</span>
                <span class="text-content-muted text-xs tabular-nums">{{
                  formatTime(item.created_at)
                }}</span>
              </button>
            </li>
          </ol>
        </ScrollArea>

        <div class="flex min-h-0 flex-col gap-3 overflow-hidden">
          <p v-if="selectedVersion === null" class="text-content-muted text-sm">
            {{ t('history.selectPrompt') }}
          </p>
          <template v-else>
            <div class="flex shrink-0 items-center justify-between gap-2">
              <div class="min-w-0">
                <p class="text-sm font-medium">
                  {{ t('history.version', { n: selectedVersion }) }}
                </p>
                <p v-if="parsedLabel" class="text-content-muted truncate text-xs">
                  {{ parsedLabel }}
                </p>
              </div>
              <Button size="sm" :disabled="restoring" @click="onRestore">
                {{ t('common.action.restore') }}
              </Button>
            </div>
            <ScrollArea class="min-h-0 flex-1">
              <ErrorState
                v-if="
                  detailError &&
                  !structuredHunks.length &&
                  !visibleRawChanges.length &&
                  !selectedIsFirst
                "
                :message="
                  detailErr instanceof Error ? detailErr.message : t('common.error.generic')
                "
                @retry="refetchDetail()"
              />
              <ul v-else-if="structuredHunks.length" class="flex flex-col gap-2 pr-3 text-xs">
                <li
                  v-for="hunk in structuredHunks"
                  :key="hunk.path"
                  class="border-border-subtle rounded-md border p-2 font-mono"
                >
                  <p class="font-medium">{{ hunk.path }}</p>
                  <p class="text-danger whitespace-pre-wrap">- {{ displayValue(hunk.old) }}</p>
                  <p class="text-success whitespace-pre-wrap">+ {{ displayValue(hunk.new) }}</p>
                </li>
              </ul>
              <p v-else-if="selectedIsFirst" class="text-content-muted text-xs">
                {{ t('history.firstVersion') }}
              </p>
              <ul
                v-else-if="visibleRawChanges.length"
                class="border-border-subtle flex flex-col gap-1 rounded-md border p-2 pr-3 font-mono text-xs"
              >
                <li
                  v-for="(hunk, index) in visibleRawChanges"
                  :key="`${hunk.op}-${index}-${hunk.text}`"
                >
                  <p v-if="hunk.op === 'del'" class="text-danger whitespace-pre-wrap">
                    - {{ hunk.text }}
                  </p>
                  <p v-else-if="hunk.op === 'add'" class="text-success whitespace-pre-wrap">
                    + {{ hunk.text }}
                  </p>
                </li>
              </ul>
              <ListSkeleton v-else-if="detailPending" :rows="4" />
              <p v-else-if="rawChanges.length" class="text-content-muted text-xs">
                {{ t('history.internalOnly') }}
              </p>
              <p v-else class="text-content-muted text-xs">{{ t('history.noDiff') }}</p>
            </ScrollArea>
          </template>
        </div>
      </div>
    </DialogContent>
  </Dialog>
</template>
