<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'

import { ApiError } from '@/api/client'
import type { Collection } from '@/api/collections'
import {
  enqueueIcsSubscriptionSync,
  fetchIcsSubscriptions,
  patchIcsSubscription,
  unsubscribeIcsSubscription,
  type IcsSubscriptionOut,
} from '@/api/icsImport'
import { queryKeys } from '@/api/queryKeys'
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
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group'
import { useToast } from '@/composables/useToast'

const props = defineProps<{ calendars: Collection[] }>()

const { t, locale } = useI18n()
const queryClient = useQueryClient()
const toasts = useToast()
const intervalDrafts = reactive<Record<number, string>>({})
const pendingId = ref<number | null>(null)
const unsubscribeTarget = ref<IcsSubscriptionOut | null>(null)
const unsubscribeChoice = ref<'keep' | 'delete'>('keep')
const maxSyncIntervalSeconds = 2_147_483_647

const subscriptionsQuery = useQuery({
  queryKey: queryKeys.icsSubscriptions.all,
  queryFn: ({ signal }) => fetchIcsSubscriptions(signal),
  refetchInterval: 30_000,
})
const subscriptions = computed(() => subscriptionsQuery.data.value?.items ?? [])
const pending = computed(() => subscriptionsQuery.isPending.value)
const errorMessage = computed(() => {
  if (!subscriptionsQuery.isError.value) return null
  const error = subscriptionsQuery.error.value
  return error instanceof ApiError ? sanitizeUrl(error.message) : t('common.error.generic')
})

watch(
  subscriptions,
  (items) => {
    for (const item of items) {
      if (intervalDrafts[item.id] === undefined) {
        intervalDrafts[item.id] = String(item.sync_interval_seconds)
      }
    }
  },
  { immediate: true },
)

const unsubscribeOpen = computed({
  get: () => unsubscribeTarget.value !== null,
  set: (open: boolean) => {
    if (!open && pendingId.value === null) unsubscribeTarget.value = null
  },
})

function calendarName(collectionId: number): string {
  return props.calendars.find((item) => item.id === collectionId)?.name ?? String(collectionId)
}

function formatTimestamp(value: string | null): string {
  if (!value) return t('app.calendar.manage.icsSubscriptions.never')
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return t('app.calendar.manage.icsSubscriptions.never')
  return new Intl.DateTimeFormat(locale.value, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(date)
}

function intervalCanSave(item: IcsSubscriptionOut): boolean {
  return intervalIsValid(item) && Number(intervalDrafts[item.id]) !== item.sync_interval_seconds
}

function intervalIsValid(item: IcsSubscriptionOut): boolean {
  const value = Number(intervalDrafts[item.id])
  return Number.isSafeInteger(value) && value >= 1 && value <= maxSyncIntervalSeconds
}

function writeError(error: unknown): void {
  toasts.error(error instanceof ApiError ? sanitizeUrl(error.message) : t('common.error.generic'))
}

function sanitizeUrl(message: string): string {
  return message.replace(
    /(?:https?|webcal):\/\/[^\s"'<>]+/gi,
    t('app.calendar.manage.icsImport.hiddenUrl'),
  )
}

function invalidate(): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: queryKeys.icsSubscriptions.all })
}

async function toggle(item: IcsSubscriptionOut): Promise<void> {
  if (pendingId.value !== null) return
  const resume = !item.enabled || item.stopped
  pendingId.value = item.id
  try {
    await patchIcsSubscription(item.id, { enabled: resume })
    toasts.success(
      t(
        resume
          ? 'app.calendar.manage.icsSubscriptions.resumedToast'
          : 'app.calendar.manage.icsSubscriptions.pausedToast',
      ),
    )
    await invalidate()
  } catch (error) {
    writeError(error)
  } finally {
    pendingId.value = null
  }
}

async function saveInterval(item: IcsSubscriptionOut): Promise<void> {
  if (pendingId.value !== null) return
  const value = Number(intervalDrafts[item.id])
  if (!Number.isSafeInteger(value) || value < 1 || value > maxSyncIntervalSeconds) {
    toasts.error(t('app.calendar.manage.icsSubscriptions.intervalInvalid'))
    return
  }
  pendingId.value = item.id
  try {
    const updated = await patchIcsSubscription(item.id, { sync_interval_seconds: value })
    intervalDrafts[item.id] = String(updated.sync_interval_seconds)
    toasts.success(t('app.calendar.manage.icsSubscriptions.intervalSaved'))
    await invalidate()
  } catch (error) {
    writeError(error)
  } finally {
    pendingId.value = null
  }
}

async function syncNow(item: IcsSubscriptionOut): Promise<void> {
  if (pendingId.value !== null) return
  pendingId.value = item.id
  try {
    await enqueueIcsSubscriptionSync(item.id)
    toasts.success(t('app.calendar.manage.icsSubscriptions.syncQueued'))
    await invalidate()
  } catch (error) {
    writeError(error)
  } finally {
    pendingId.value = null
  }
}

function openUnsubscribe(item: IcsSubscriptionOut): void {
  unsubscribeChoice.value = 'keep'
  unsubscribeTarget.value = item
}

async function submitUnsubscribe(): Promise<void> {
  const target = unsubscribeTarget.value
  if (!target || pendingId.value !== null) return
  pendingId.value = target.id
  try {
    await unsubscribeIcsSubscription(target.id, unsubscribeChoice.value === 'delete')
    toasts.success(t('app.calendar.manage.icsSubscriptions.unsubscribed'))
    unsubscribeTarget.value = null
    await Promise.all([
      invalidate(),
      queryClient.invalidateQueries({ queryKey: queryKeys.collections.calendar }),
      queryClient.invalidateQueries({ queryKey: queryKeys.events.all }),
    ])
  } catch (error) {
    writeError(error)
  } finally {
    pendingId.value = null
  }
}
</script>

<template>
  <section class="flex flex-col gap-3" aria-labelledby="ics-subscriptions-title">
    <h2 id="ics-subscriptions-title" class="text-content text-base font-medium">
      {{ t('app.calendar.manage.icsSubscriptions.title') }}
    </h2>

    <ListSkeleton v-if="pending" />
    <ErrorState
      v-else-if="errorMessage && subscriptions.length === 0"
      :message="errorMessage"
      @retry="subscriptionsQuery.refetch()"
    />
    <p
      v-else-if="subscriptions.length === 0"
      class="text-content-muted border-border-subtle rounded-md border px-3 py-4 text-sm"
    >
      {{ t('app.calendar.manage.icsSubscriptions.empty') }}
    </p>
    <ul v-else class="border-border-subtle divide-y overflow-hidden rounded-md border">
      <li v-for="item in subscriptions" :key="item.id" class="flex flex-col gap-3 p-3 sm:p-4">
        <div class="flex min-w-0 flex-col gap-1">
          <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
            <h3 class="text-content min-w-0 truncate text-sm font-medium">{{ item.name }}</h3>
            <span class="text-content-muted text-xs" :class="item.stopped && 'text-danger'">
              {{
                item.stopped
                  ? t('app.calendar.manage.icsSubscriptions.stopped')
                  : item.enabled
                    ? t('app.calendar.manage.icsSubscriptions.enabled')
                    : t('app.calendar.manage.icsSubscriptions.paused')
              }}
            </span>
          </div>
          <p class="text-content-muted text-xs">
            {{
              t('app.calendar.manage.icsSubscriptions.calendar', {
                name: calendarName(item.collection_id),
              })
            }}
          </p>
          <p class="text-content-muted text-xs">
            {{
              t('app.calendar.manage.icsSubscriptions.lastSync', {
                time: formatTimestamp(item.last_sync_at),
              })
            }}
          </p>
          <p v-if="item.last_success_at" class="text-content-muted text-xs">
            {{
              t('app.calendar.manage.icsSubscriptions.lastSuccess', {
                time: formatTimestamp(item.last_success_at),
              })
            }}
          </p>
          <p v-if="item.consecutive_failures > 0" class="text-content-muted text-xs">
            {{
              t('app.calendar.manage.icsSubscriptions.failures', {
                count: item.consecutive_failures,
              })
            }}
          </p>
          <p v-if="item.last_error" class="text-danger break-words text-xs">
            {{
              t('app.calendar.manage.icsSubscriptions.lastError', {
                message: sanitizeUrl(item.last_error),
              })
            }}
          </p>
        </div>

        <div
          class="flex flex-col gap-3 border-t border-border-subtle pt-3 sm:flex-row sm:items-end sm:justify-between"
        >
          <div class="flex items-end gap-2">
            <div class="flex max-w-48 flex-col gap-1">
              <Label :for="`ics-interval-${item.id}`" class="text-xs">
                {{ t('app.calendar.manage.icsSubscriptions.interval') }}
              </Label>
              <Input
                :id="`ics-interval-${item.id}`"
                v-model="intervalDrafts[item.id]"
                type="number"
                min="1"
                :max="maxSyncIntervalSeconds"
                step="1"
                class="h-9"
                :aria-invalid="!intervalIsValid(item)"
              />
              <p v-if="!intervalIsValid(item)" class="text-danger text-xs" role="alert">
                {{ t('app.calendar.manage.icsSubscriptions.intervalInvalid') }}
              </p>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              :disabled="pendingId !== null || !intervalCanSave(item)"
              @click="saveInterval(item)"
            >
              {{ t('app.calendar.manage.icsSubscriptions.saveInterval') }}
            </Button>
          </div>
          <div class="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              :disabled="pendingId !== null"
              @click="toggle(item)"
            >
              {{
                t(
                  item.enabled && !item.stopped
                    ? 'app.calendar.manage.icsSubscriptions.pause'
                    : 'app.calendar.manage.icsSubscriptions.resume',
                )
              }}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              :disabled="pendingId !== null"
              @click="syncNow(item)"
            >
              {{ t('app.calendar.manage.icsSubscriptions.syncNow') }}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              :disabled="pendingId !== null"
              @click="openUnsubscribe(item)"
            >
              {{ t('app.calendar.manage.icsSubscriptions.unsubscribe') }}
            </Button>
          </div>
        </div>
      </li>
    </ul>

    <Dialog v-model:open="unsubscribeOpen">
      <DialogContent class="z-overlay sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {{
              t('app.calendar.manage.icsSubscriptions.unsubscribeTitle', {
                name: unsubscribeTarget?.name ?? '',
              })
            }}
          </DialogTitle>
          <DialogDescription>
            {{ t('app.calendar.manage.icsSubscriptions.unsubscribeDescription') }}
          </DialogDescription>
        </DialogHeader>
        <RadioGroup v-model="unsubscribeChoice" class="gap-3">
          <label
            class="border-border-subtle flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2"
          >
            <RadioGroupItem value="keep" class="mt-0.5" />
            <span class="flex flex-col gap-1">
              <span class="text-content text-sm font-medium">
                {{ t('app.calendar.manage.icsSubscriptions.keepEvents') }}
              </span>
              <span class="text-content-muted text-xs">
                {{ t('app.calendar.manage.icsSubscriptions.keepEventsHint') }}
              </span>
            </span>
          </label>
          <label
            class="border-border-subtle flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2"
          >
            <RadioGroupItem value="delete" class="mt-0.5" />
            <span class="flex flex-col gap-1">
              <span class="text-content text-sm font-medium">
                {{ t('app.calendar.manage.icsSubscriptions.deleteEvents') }}
              </span>
              <span class="text-content-muted text-xs">
                {{ t('app.calendar.manage.icsSubscriptions.deleteEventsHint') }}
              </span>
            </span>
          </label>
        </RadioGroup>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            :disabled="pendingId !== null"
            @click="unsubscribeOpen = false"
          >
            {{ t('common.action.cancel') }}
          </Button>
          <Button
            type="button"
            :variant="unsubscribeChoice === 'delete' ? 'destructive' : 'default'"
            :disabled="pendingId !== null"
            @click="submitUnsubscribe"
          >
            {{ t('app.calendar.manage.icsSubscriptions.confirmUnsubscribe') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </section>
</template>
