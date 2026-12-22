<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { api, isApiError } from '@/api/client'
import type { components } from '@/api/generated/schema'
import { queryKeys } from '@/api/queryKeys'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { confirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'

export type OverlayKind = 'none' | 'patch' | 'hide' | 'add'
export interface OverlayFields {
  summary?: string | null
  location?: string | null
  status?: string | null
  description?: string | null
  start?: string | null
  end?: string | null
  due?: string | null
}
type Scope = 'this' | 'this_and_future' | 'all'
const open = defineModel<boolean>('open', { default: false })
const props = withDefaults(
  defineProps<{
    overlay: OverlayKind
    overlayHidden?: boolean
    i18nPrefix: 'app.calendar' | 'app.tasks'
    current: OverlayFields
    resourceId: string | number
    collectionId: number
    uid: string | null
    etag?: string | null
    recurrenceId?: string | null
    isAllDay?: boolean
  }>(),
  { overlayHidden: false, recurrenceId: null },
)
const emit = defineEmits<{ cleared: [] }>()
const { t } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
type Original = components['schemas']['OverlayOriginalOut'] & {
  current_text?: OverlayFields
  available_scopes?: Scope[]
}
const original = ref<Original | null>(null)
const effectiveCurrent = computed(() => ({ ...props.current, ...original.value?.current_text }))
const availableScopes = computed<Scope[]>(
  () =>
    original.value?.available_scopes ??
    (props.recurrenceId ? ['this', 'this_and_future', 'all'] : ['all']),
)
const loading = ref(false)
const failed = ref(false)
const refresh = ref(0)
const busy = ref(false)
const differencesOnly = ref(false)
const scope = ref<Scope>('all')
const kind = computed(() => (props.i18nPrefix === 'app.calendar' ? 'events' : 'tasks'))
const resourcePath = computed(
  () => `/${kind.value}/${encodeURIComponent(String(props.resourceId))}`,
)
const basePath = computed(() => `${resourcePath.value}/overlay`)
const isAdd = computed(() => props.overlay === 'add')
const keys = ['summary', 'location', 'status', 'description', 'start', 'end', 'due'] as const
const rows = computed(() =>
  keys.filter(
    (key) =>
      (key in props.current ||
        effectiveCurrent.value[key] != null ||
        original.value?.[key] != null) &&
      (!differencesOnly.value || changed(key)),
  ),
)
const labels: Record<string, string> = { start: 'dtstart', end: 'dtend' }
function display(value: string | null | undefined): string {
  return value == null || value === '' ? '—' : value
}
function canRestore(key: keyof OverlayFields): boolean {
  const fields = original.value?.restorable_fields?.[scope.value] ?? []
  const field = labels[key] ?? key
  if (kind.value === 'tasks' && field === 'status') {
    return ['status', 'percent_complete', 'completed'].some((name) => fields.includes(name))
  }
  return ['dtstart', 'dtend', 'due'].includes(field)
    ? ['dtstart', 'dtend', 'due', 'tzid', 'time_type'].some((name) => fields.includes(name))
    : fields.includes(field)
}
function changed(key: keyof OverlayFields): boolean {
  const current = effectiveCurrent.value[key] ?? null
  const source = original.value?.[key] ?? null
  if (current === source || (!current && !source)) return false
  if (current && source && (key === 'start' || key === 'end' || key === 'due')) {
    const dateOnly = /^\d{4}-\d{2}-\d{2}$/
    if (dateOnly.test(current) || dateOnly.test(source)) {
      return original.value?.current_text?.[key] != null || !props.isAllDay
        ? current !== source
        : current.slice(0, 10) !== source.slice(0, 10)
    }
    const a = Date.parse(current)
    const b = Date.parse(source)
    if (Number.isFinite(a) && Number.isFinite(b)) return a !== b
  }
  return true
}
watch(
  [open, () => props.resourceId, () => props.recurrenceId, refresh],
  async ([shown], _, onCleanup) => {
    if (!shown) return
    scope.value = props.recurrenceId ? 'this' : 'all'
    original.value = null
    failed.value = false
    if (isAdd.value) {
      loading.value = false
      return
    }
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    loading.value = true
    try {
      const loaded = await api.get<Original | null>(`${basePath.value}/original`, {
        query: { recurrence_id: props.recurrenceId },
        signal: controller.signal,
        networkOnly: true,
      })
      if (controller.signal.aborted) return
      original.value = loaded
      scope.value =
        availableScopes.value.find((value) => value === 'this') ??
        availableScopes.value.find((value) => value === 'this_and_future') ??
        'all'
    } catch {
      if (!controller.signal.aborted) failed.value = true
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  },
  { immediate: true },
)
async function clear(field?: keyof OverlayFields): Promise<void> {
  const prefix = props.i18nPrefix
  const resourceKind = kind.value
  const path = resourcePath.value
  const etag = original.value?.etag
  const selectedScope = scope.value
  const recurrenceId = props.recurrenceId
  const deletingAdd = isAdd.value
  const { collectionId, uid, etag: addEtag } = props
  const ok = await confirm({
    title: t(`${prefix}.overlayInfo.${deletingAdd ? 'deleteAdd' : 'confirmTitle'}`),
    description: deletingAdd
      ? t(`${props.i18nPrefix}.overlayInfo.confirmAdd`)
      : t(`${props.i18nPrefix}.overlayInfo.confirmClear`, {
          scope: t(
            `${props.i18nPrefix}.overlayInfo.${selectedScope === 'this_and_future' ? 'thisAndFuture' : selectedScope}`,
          ),
          field: field
            ? t(
                `${props.i18nPrefix}.overlayInfo.${['start', 'end', 'due'].includes(field) ? 'timeGroup' : kind.value === 'tasks' && field === 'status' ? 'completionGroup' : field}`,
              )
            : t(`${props.i18nPrefix}.overlayInfo.allFields`),
        }),
    confirmLabel: t(`${props.i18nPrefix}.overlayInfo.confirmAction`),
    destructive: true,
  })
  if (
    !ok ||
    busy.value ||
    path !== resourcePath.value ||
    collectionId !== props.collectionId ||
    uid !== props.uid ||
    recurrenceId !== props.recurrenceId
  )
    return
  const invalidate = () =>
    queryClient.invalidateQueries({
      queryKey: resourceKind === 'events' ? queryKeys.events.all : queryKeys.tasks.all,
    })
  busy.value = true
  try {
    if (deletingAdd) {
      if (!addEtag || !uid) return
      await api.delete(`/calendars/${collectionId}/overlays/add`, {
        query: { uid },
        ifMatch: addEtag,
      })
      await invalidate()
      emit('cleared')
      open.value = false
      toasts.success(t(`${prefix}.overlayInfo.addDeleted`))
      return
    }
    const result = await api.post<components['schemas']['OverlayUndoOut']>(
      `${path}/overlay/clear`,
      {
        scope: selectedScope,
        recurrence_id: selectedScope === 'all' ? null : recurrenceId,
        ...(field ? { fields: [labels[field] ?? field] } : {}),
      },
      { ifMatch: etag },
    )
    await invalidate()
    emit('cleared')
    open.value = false
    toasts.undo(
      t(
        props.i18nPrefix === 'app.tasks'
          ? 'app.tasks.toast.overlayCleared'
          : 'app.calendar.overlayCleared',
      ),
      {
        label: t('common.action.undo'),
        onClick: () => {
          void api
            .post(`/${resourceKind}/overlay/undo`, { undo_token: result.undo_token })
            .then(async () => {
              await invalidate()
              toasts.success(t(`${props.i18nPrefix}.overlayInfo.undone`))
            })
            .catch((error: unknown) =>
              toasts.error(error instanceof Error ? error.message : t('common.error.generic')),
            )
        },
      },
    )
  } catch (error) {
    if (isApiError(error) && error.isConflict) {
      toasts.error(t(`${prefix}.overlayInfo.changedSinceOpened`))
      if (deletingAdd) {
        await invalidate()
        open.value = false
      } else {
        refresh.value += 1
      }
    } else {
      toasts.error(error instanceof Error ? error.message : t('common.error.generic'))
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Sheet v-model:open="open">
    <SheetContent
      class="z-overlay flex flex-col gap-4 overflow-y-auto"
      data-testid="overlay-info-sheet"
    >
      <SheetHeader
        ><SheetTitle>{{ t(`${i18nPrefix}.overlayInfo.title`) }}</SheetTitle></SheetHeader
      >
      <div class="flex shrink-0 flex-col gap-4 px-4">
        <p v-if="isAdd" class="text-content-muted text-sm">
          {{ t(`${i18nPrefix}.overlayInfo.noOriginal`) }}
        </p>
        <p v-else-if="loading" class="text-content-muted text-sm">
          {{ t(`${i18nPrefix}.overlayInfo.loading`) }}
        </p>
        <p v-else-if="failed" role="alert" class="text-sm">
          {{ t(`${i18nPrefix}.overlayInfo.loadFailed`) }}
        </p>
        <div v-else class="space-y-3 text-sm">
          <label class="flex items-center gap-2"
            ><input v-model="differencesOnly" type="checkbox" />{{
              t(`${i18nPrefix}.overlayInfo.differencesOnly`)
            }}</label
          >
          <div
            v-for="key in rows"
            :key="key"
            class="rounded border border-border-subtle p-3"
            :class="changed(key) && 'border-primary'"
            :data-testid="`overlay-field-${key}`"
          >
            <div class="flex items-center justify-between gap-2">
              <strong>{{ t(`${i18nPrefix}.overlayInfo.${key}`) }}</strong>
              <Button
                v-if="overlay === 'patch' && canRestore(key)"
                variant="ghost"
                size="sm"
                :disabled="busy"
                @click="clear(key)"
                >{{
                  t(
                    `${i18nPrefix}.overlayInfo.${['start', 'end', 'due'].includes(key) ? 'restoreTime' : kind === 'tasks' && key === 'status' ? 'restoreCompletion' : 'restoreField'}`,
                  )
                }}</Button
              >
            </div>
            <p class="whitespace-pre-wrap break-words">
              {{ t(`${i18nPrefix}.overlayInfo.current`) }}: {{ display(effectiveCurrent[key]) }}
            </p>
            <p class="text-content-muted whitespace-pre-wrap break-words">
              {{ t(`${i18nPrefix}.overlayInfo.original`) }}: {{ display(original?.[key]) }}
            </p>
          </div>
        </div>
        <label v-if="recurrenceId && !isAdd" class="flex flex-col gap-1 text-sm">
          {{ t(`${i18nPrefix}.overlayInfo.scope`) }}
          <select
            v-model="scope"
            class="rounded border border-border-subtle bg-surface p-2"
            data-testid="overlay-scope"
          >
            <option v-if="availableScopes.includes('this')" value="this">
              {{ t(`${i18nPrefix}.overlayInfo.this`) }}
            </option>
            <option v-if="availableScopes.includes('this_and_future')" value="this_and_future">
              {{ t(`${i18nPrefix}.overlayInfo.thisAndFuture`) }}
            </option>
            <option v-if="availableScopes.includes('all')" value="all">
              {{ t(`${i18nPrefix}.overlayInfo.all`) }}
            </option>
          </select>
        </label>
      </div>
      <SheetFooter class="shrink-0">
        <Button
          type="button"
          variant="outline"
          data-testid="clear-overlay"
          :disabled="busy || (isAdd ? !etag || !uid : loading || failed || !availableScopes.length)"
          @click="clear()"
        >
          {{ t(`${i18nPrefix}.overlayInfo.${isAdd ? 'deleteAdd' : 'restoreAll'}`) }}
        </Button>
      </SheetFooter>
    </SheetContent>
  </Sheet>
</template>
