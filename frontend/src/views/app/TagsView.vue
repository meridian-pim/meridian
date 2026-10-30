<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowDown, ArrowUp, GripVertical, Hash } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import { queryKeys } from '@/api/queryKeys'
import {
  deleteTag,
  fetchTagOperation,
  fetchTags,
  isTagOperation,
  patchTag,
  reorderTags,
  type Tag,
  type TagOperation,
} from '@/api/tags'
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
import { Progress } from '@/components/ui/progress'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { findMergeTarget, isTagHexColor, normalizeTagName, rewriteEstimate } from '@/lib/tags'

const POLL_MS = 1500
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
const TERMINAL = new Set(['done', 'failed', 'cancelled'])

const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()

const tagsQuery = useQuery({
  queryKey: queryKeys.tags.all,
  queryFn: ({ signal }) => fetchTags(signal),
})

const pendingOrder = ref<string[] | null>(null)
const draggingTagName = ref<string | null>(null)
const reorderBusy = ref(false)
const tags = computed(() => {
  const items = tagsQuery.data.value?.items ?? []
  if (!pendingOrder.value) return items
  const remaining = new Map(items.map((tag) => [tag.name, tag]))
  const ordered = pendingOrder.value.flatMap((name) => {
    const tag = remaining.get(name)
    if (!tag) return []
    remaining.delete(name)
    return [tag]
  })
  return [...ordered, ...remaining.values()]
})

const errorMessage = computed(() => {
  if (!tagsQuery.isError.value) return null
  const err = tagsQuery.error.value
  return err instanceof ApiError ? err.message : t('common.error.generic')
})
const pending = computed(() => tagsQuery.isPending.value && tags.value.length === 0)

const operationId = ref<number | null>(null)
const progressEstimate = ref(0)
const colorBusy = ref<string | null>(null)
const writeBusy = ref(false)

const operationQuery = useQuery({
  queryKey: computed(() => ['tag-operations', operationId.value] as const),
  queryFn: ({ signal }) => fetchTagOperation(operationId.value as number, signal),
  enabled: computed(() => operationId.value != null),
  refetchInterval: (query) => {
    const state = query.state.data?.state
    return state && TERMINAL.has(state) ? false : POLL_MS
  },
  refetchIntervalInBackground: false,
})

const operation = computed(() => operationQuery.data.value)
const rewriteBusy = computed(() => {
  const state = operation.value?.state
  return operationId.value != null && (state == null || state === 'pending' || state === 'running')
})
const orderControlsDisabled = computed(
  () => reorderBusy.value || writeBusy.value || rewriteBusy.value,
)
const progressTotal = computed(() => {
  const reported = operation.value?.total ?? 0
  return reported > 0 ? reported : progressEstimate.value
})
const progressPercent = computed(() => {
  if (progressTotal.value <= 0) return 0
  return Math.min(100, Math.round(((operation.value?.processed ?? 0) / progressTotal.value) * 100))
})
const progressLabel = computed(() => {
  const op = operation.value
  if (!op || (op.processed === 0 && op.total === 0 && progressEstimate.value === 0)) {
    return t('app.tags.progressWaiting')
  }
  const processed = op.processed
  if ((op.total ?? 0) > 0) {
    return t('app.tags.progress', { processed, total: op.total })
  }
  return t('app.tags.progressEstimated', { processed, total: progressEstimate.value })
})

const renaming = ref<Tag | null>(null)
const renameDraft = ref('')
const renameError = ref('')
const mergeTarget = computed(() =>
  renaming.value ? findMergeTarget(tags.value, renaming.value.name, renameDraft.value) : undefined,
)
const renameKind = computed<'empty' | 'noop' | 'merge' | 'rename'>(() => {
  if (!renaming.value) return 'noop'
  const display = renameDraft.value.trim()
  if (!normalizeTagName(display)) return 'empty'
  if (display === renaming.value.display_name) return 'noop'
  return mergeTarget.value ? 'merge' : 'rename'
})
const renameWarning = computed(() => {
  if (!renaming.value || renameKind.value === 'empty' || renameKind.value === 'noop') return ''
  const n = rewriteEstimate(renaming.value, mergeTarget.value)
  if (renameKind.value === 'merge' && mergeTarget.value) {
    return t('app.tags.mergeWarning', { target: mergeTarget.value.display_name, n })
  }
  return t('app.tags.renameWarning', { n })
})

async function invalidateRelated(): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.tags.all }),
    queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
    queryClient.invalidateQueries({ queryKey: queryKeys.tasks.all }),
    queryClient.invalidateQueries({ queryKey: queryKeys.contacts.all }),
  ])
}

function clearOperation(): void {
  operationId.value = null
  progressEstimate.value = 0
}

function startOperation(op: TagOperation, estimate: number): void {
  progressEstimate.value = estimate
  queryClient.setQueryData(['tag-operations', op.id], op)
  operationId.value = op.id
}

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? error.message : t('common.error.generic'))
}

async function saveOrder(next: Tag[]): Promise<void> {
  if (orderControlsDisabled.value) return
  const names = next.map((tag) => tag.name)
  if (names.length < 2) return

  pendingOrder.value = names
  reorderBusy.value = true
  try {
    await reorderTags(names)
    await queryClient.invalidateQueries()
  } catch (error) {
    pendingOrder.value = null
    writeError(error)
    await queryClient.invalidateQueries({ queryKey: queryKeys.tags.all })
  } finally {
    pendingOrder.value = null
    reorderBusy.value = false
  }
}

function moveTag(index: number, offset: -1 | 1): void {
  const targetIndex = index + offset
  if (orderControlsDisabled.value || targetIndex < 0 || targetIndex >= tags.value.length) return
  const next = [...tags.value]
  const [tag] = next.splice(index, 1)
  if (!tag) return
  next.splice(targetIndex, 0, tag)
  void saveOrder(next)
}

function onTagDragStart(event: DragEvent, name: string): void {
  if (orderControlsDisabled.value) {
    event.preventDefault()
    return
  }
  draggingTagName.value = name
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', name)
  }
}

function onTagDragOver(event: DragEvent): void {
  if (!draggingTagName.value || orderControlsDisabled.value) return
  event.preventDefault()
  if (event.dataTransfer) event.dataTransfer.dropEffect = 'move'
}

function onTagDrop(event: DragEvent, targetName: string): void {
  event.preventDefault()
  const sourceName = draggingTagName.value ?? event.dataTransfer?.getData('text/plain')
  draggingTagName.value = null
  if (!sourceName || sourceName === targetName || orderControlsDisabled.value) return

  const next = [...tags.value]
  const sourceIndex = next.findIndex((tag) => tag.name === sourceName)
  const targetIndex = next.findIndex((tag) => tag.name === targetName)
  if (sourceIndex < 0 || targetIndex < 0) return

  const row = event.currentTarget
  const bounds = row instanceof HTMLElement ? row.getBoundingClientRect() : null
  let insertIndex =
    targetIndex + (bounds && event.clientY >= bounds.top + bounds.height / 2 ? 1 : 0)
  const [tag] = next.splice(sourceIndex, 1)
  if (!tag) return
  if (sourceIndex < insertIndex) insertIndex -= 1
  next.splice(insertIndex, 0, tag)
  void saveOrder(next)
}

function sameColor(current: string | null, next: string | null): boolean {
  if (current === next) return true
  if (!current || !next) return false
  return current.toLowerCase() === next.toLowerCase()
}

async function applyColor(tag: Tag, color: string | null): Promise<void> {
  if (sameColor(tag.color, color)) return
  colorBusy.value = tag.name
  try {
    const result = await patchTag(tag.name, { color })
    if (isTagOperation(result)) {
      startOperation(result, rewriteEstimate(tag))
      return
    }
    await queryClient.invalidateQueries({ queryKey: queryKeys.tags.all })
  } catch (error) {
    writeError(error)
  } finally {
    colorBusy.value = null
  }
}

function openRename(tag: Tag): void {
  renaming.value = tag
  renameDraft.value = tag.display_name
  renameError.value = ''
}

function closeRename(): void {
  renaming.value = null
  renameDraft.value = ''
  renameError.value = ''
}

async function submitRename(): Promise<void> {
  const tag = renaming.value
  if (!tag) return
  const display = renameDraft.value.trim()
  if (!normalizeTagName(display)) {
    renameError.value = t('app.tags.nameRequired')
    return
  }
  if (display === tag.display_name) {
    closeRename()
    return
  }
  if (rewriteBusy.value) {
    toasts.info(t('app.tags.busy'))
    return
  }
  const estimate = rewriteEstimate(tag, mergeTarget.value)
  writeBusy.value = true
  try {
    const result = await patchTag(tag.name, { name: display })
    closeRename()
    if (isTagOperation(result)) {
      startOperation(result, estimate)
      return
    }
    await invalidateRelated()
  } catch (error) {
    writeError(error)
  } finally {
    writeBusy.value = false
  }
}

async function onDelete(tag: Tag): Promise<void> {
  if (rewriteBusy.value) {
    toasts.info(t('app.tags.busy'))
    return
  }
  const n = rewriteEstimate(tag)
  const ok = await confirm({
    title: t('app.tags.deleteTitle', { name: tag.display_name }),
    description: t('app.tags.deleteBody', { n }),
    confirmLabel: t('app.tags.delete'),
    destructive: true,
  })
  if (!ok) return
  writeBusy.value = true
  try {
    const result = await deleteTag(tag.name)
    startOperation(result, n)
  } catch (error) {
    writeError(error)
  } finally {
    writeBusy.value = false
  }
}

function applyHex(tag: Tag, raw: string): void {
  const value = raw.trim()
  if (value === '') {
    void applyColor(tag, null)
    return
  }
  if (isTagHexColor(value)) void applyColor(tag, value)
}

function onHexChange(tag: Tag, event: Event): void {
  const target = event.target
  if (target instanceof HTMLInputElement) applyHex(tag, target.value)
}

function onNativeColor(tag: Tag, event: Event): void {
  const target = event.target
  if (target instanceof HTMLInputElement && isTagHexColor(target.value)) {
    void applyColor(tag, target.value)
  }
}

watch(
  () => operationQuery.data.value,
  async (op) => {
    if (!op) return
    if (op.state === 'done') {
      await invalidateRelated()
      toasts.success(t('app.tags.done'))
      clearOperation()
      return
    }
    if (op.state === 'failed') {
      await invalidateRelated()
      toasts.error(op.error?.trim() || t('common.error.generic'))
      return
    }
    if (op.state === 'cancelled') {
      await invalidateRelated()
      toasts.warning(t('app.tags.cancelled'))
    }
  },
)

watch(
  () => operationQuery.isError.value,
  (isError) => {
    if (!isError) return
    const err = operationQuery.error.value
    writeError(err)
    clearOperation()
  },
)
</script>

<template>
  <section class="mx-auto flex w-full max-w-2xl flex-col gap-6 px-6 py-8">
    <h1 class="text-content text-xl font-semibold">{{ t('app.nav.tags') }}</h1>
    <p v-if="tags.length > 1" class="text-content-muted -mt-4 text-xs" role="status">
      {{ reorderBusy ? t('app.tags.orderSaving') : t('app.tags.sortHint') }}
    </p>

    <div
      v-if="operationId != null"
      data-testid="tag-progress"
      class="border-border-subtle flex flex-col gap-2 rounded-md border px-3 py-2"
      role="status"
      aria-live="polite"
    >
      <p class="text-content text-sm">{{ progressLabel }}</p>
      <Progress :model-value="progressPercent" />
      <p v-if="operation?.state === 'failed' && operation.error" class="text-danger text-xs">
        {{ operation.error }}
      </p>
      <Button
        v-if="operation && TERMINAL.has(operation.state) && operation.state !== 'done'"
        type="button"
        variant="outline"
        size="sm"
        class="self-start"
        @click="clearOperation"
      >
        {{ t('app.tags.dismissProgress') }}
      </Button>
    </div>

    <ListSkeleton v-if="pending" />
    <ErrorState
      v-else-if="errorMessage && tags.length === 0"
      :message="errorMessage"
      @retry="tagsQuery.refetch()"
    />
    <EmptyState
      v-else-if="tags.length === 0"
      :description="t('app.tags.empty')"
      :action-label="t('app.tags.emptyAction')"
      :icon="Hash"
      :action-to="{ name: 'app-overview' }"
    />
    <ul v-else class="divide-border-subtle border-border-subtle divide-y rounded-md border">
      <li
        v-for="tag in tags"
        :key="tag.name"
        class="flex min-h-10 items-center gap-3 px-3 py-2"
        :class="draggingTagName === tag.name && 'opacity-50'"
        data-testid="tag-row"
        :data-name="tag.name"
        @dragover="onTagDragOver"
        @drop="onTagDrop($event, tag.name)"
      >
        <div
          class="flex shrink-0 items-center gap-0.5"
          role="group"
          :aria-label="t('app.tags.sortControls')"
        >
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            class="hidden sm:inline-flex"
            :draggable="!orderControlsDisabled"
            :disabled="orderControlsDisabled"
            :aria-label="t('app.tags.dragHandle', { name: tag.display_name })"
            :title="t('app.tags.dragHandle', { name: tag.display_name })"
            data-testid="tag-drag-handle"
            @dragstart.stop="onTagDragStart($event, tag.name)"
            @dragend.stop="draggingTagName = null"
          >
            <GripVertical class="size-3" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            :disabled="orderControlsDisabled || tags[0]?.name === tag.name"
            :aria-label="t('app.tags.moveUp', { name: tag.display_name })"
            :title="t('app.tags.moveUp', { name: tag.display_name })"
            data-testid="tag-move-up"
            @click="
              moveTag(
                tags.findIndex((item) => item.name === tag.name),
                -1,
              )
            "
          >
            <ArrowUp class="size-3" />
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            :disabled="orderControlsDisabled || tags.at(-1)?.name === tag.name"
            :aria-label="t('app.tags.moveDown', { name: tag.display_name })"
            :title="t('app.tags.moveDown', { name: tag.display_name })"
            data-testid="tag-move-down"
            @click="
              moveTag(
                tags.findIndex((item) => item.name === tag.name),
                1,
              )
            "
          >
            <ArrowDown class="size-3" />
          </Button>
        </div>
        <Popover>
          <PopoverTrigger as-child>
            <button
              type="button"
              class="border-border-subtle size-6 shrink-0 rounded-sm border"
              :style="tag.color ? { backgroundColor: tag.color } : undefined"
              :class="!tag.color && 'bg-surface-sunken'"
              :aria-label="t('app.tags.colorFor', { name: tag.display_name })"
              :title="tag.color ?? t('app.tags.noColor')"
              data-testid="tag-color"
              :disabled="colorBusy === tag.name"
            />
          </PopoverTrigger>
          <PopoverContent class="w-56 p-3" align="start">
            <p class="text-content mb-2 text-xs font-medium">{{ t('app.tags.presets') }}</p>
            <div class="flex flex-wrap gap-1.5" role="group" :aria-label="t('app.tags.presets')">
              <button
                v-for="preset in PRESETS"
                :key="preset"
                type="button"
                class="border-border-subtle size-6 rounded-sm border"
                :style="{ backgroundColor: preset }"
                :aria-label="preset"
                data-testid="tag-color-preset"
                :data-color="preset"
                @click="applyColor(tag, preset)"
              />
            </div>
            <div class="mt-3 flex items-center gap-2">
              <input
                type="color"
                class="border-border-subtle size-7 cursor-pointer rounded-sm border bg-transparent p-0"
                :value="isTagHexColor(tag.color) ? tag.color : '#888888'"
                :aria-label="t('app.tags.color')"
                @input="onNativeColor(tag, $event)"
              />
              <Input
                :model-value="tag.color ?? ''"
                :aria-label="t('app.tags.hex')"
                placeholder="#RRGGBB"
                class="h-8 font-mono text-xs"
                @change="onHexChange(tag, $event)"
              />
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              class="mt-3"
              data-testid="tag-color-clear"
              :disabled="tag.color == null"
              @click="applyColor(tag, null)"
            >
              {{ t('app.tags.clearColor') }}
            </Button>
          </PopoverContent>
        </Popover>

        <div class="min-w-0 flex-1">
          <p class="text-content truncate text-sm">{{ tag.display_name }}</p>
          <p class="text-content-muted text-xs tabular-nums">
            {{ t('app.tags.count.event', { n: tag.counts.event }) }}
            ·
            {{ t('app.tags.count.task', { n: tag.counts.task }) }}
            ·
            {{ t('app.tags.count.contact', { n: tag.counts.contact }) }}
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          data-testid="tag-rename"
          :disabled="orderControlsDisabled"
          @click="openRename(tag)"
        >
          {{ t('app.tags.rename') }}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          data-testid="tag-delete"
          :disabled="orderControlsDisabled"
          @click="onDelete(tag)"
        >
          {{ t('app.tags.delete') }}
        </Button>
      </li>
    </ul>

    <Dialog :open="renaming != null" @update:open="(open) => !open && closeRename()">
      <DialogContent class="z-overlay" data-testid="tag-rename-dialog">
        <DialogHeader>
          <DialogTitle>{{
            t('app.tags.renameTitle', { name: renaming?.display_name ?? '' })
          }}</DialogTitle>
          <DialogDescription class="sr-only">{{ t('app.tags.renameLabel') }}</DialogDescription>
        </DialogHeader>
        <form class="flex flex-col gap-3" @submit.prevent="submitRename">
          <div class="flex flex-col gap-1">
            <Label for="tag-rename-input">{{ t('app.tags.renameLabel') }}</Label>
            <Input
              id="tag-rename-input"
              v-model="renameDraft"
              :aria-invalid="renameError ? true : undefined"
              :aria-describedby="
                renameError ? 'tag-rename-error' : renameWarning ? 'tag-rename-warning' : undefined
              "
            />
            <p v-if="renameError" id="tag-rename-error" class="text-danger text-xs" role="alert">
              {{ renameError }}
            </p>
          </div>
          <p
            v-if="renameWarning"
            id="tag-rename-warning"
            data-testid="tag-rename-warning"
            class="text-content-muted text-xs"
            role="status"
          >
            {{ renameWarning }}
          </p>
          <DialogFooter class="flex-row sm:justify-end">
            <Button type="button" variant="outline" @click="closeRename">{{
              t('common.action.cancel')
            }}</Button>
            <Button
              type="submit"
              :disabled="writeBusy"
              :variant="renameKind === 'merge' ? 'destructive' : 'default'"
            >
              {{ renameKind === 'merge' ? t('app.tags.mergeSubmit') : t('app.tags.renameSubmit') }}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  </section>
</template>
